// Job Card Weighing Integration
// This module adds weighing functionality to Job Cards for dispensing operations

frappe.ui.form.on('Job Card', {
    refresh(frm) {
        // Show the "Start Weighing" button only for operations configured in Medo Settings
        // (Weighing Operations). If none are configured, fall back to the name heuristic.
        // Works for both Draft (docstatus=0) and Submitted (docstatus=1) Job Cards.
        if (frm.doc.status === 'Completed' || frm.doc.status === 'Cancelled' || !frm.doc.operation) {
            return;
        }
        frappe.call({
            method: 'medo_compliance.weighing_module.api.get_weighing_operations',
            callback: (r) => {
                const configured = r.message || [];
                let is_weighing_operation;
                if (configured.length) {
                    is_weighing_operation = configured.includes(frm.doc.operation);
                } else {
                    const operation = (frm.doc.operation || '').toLowerCase();
                    is_weighing_operation = ['weigh', 'dispens', 'dosing', 'mixing']
                        .some(keyword => operation.includes(keyword));
                }
                if (is_weighing_operation) {
                    frm.add_custom_button(__('Start Weighing'), () => {
                        // The weighing console lives in the Dispensing Queue page (in-panel,
                        // refresh-safe) — route there. Fallback to the dialog shell only when
                        // the Job Card has no Work Order to anchor on.
                        if (frm.doc.work_order) {
                            window.location.href = '/app/dispensing-queue?view=weigh&wo='
                                + encodeURIComponent(frm.doc.work_order);
                        } else {
                            new WeighingModal(frm);
                        }
                    }).addClass('btn-primary-dark').css({
                        'background-color': '#171717',
                        'color': 'white',
                        'font-weight': '600'
                    });
                }
            }
        });
    },

    onload(frm) {
        // Load BOM items into custom_bom_list if empty
        if (frm.doc.docstatus === 1 && (!frm.doc.custom_bom_list || frm.doc.custom_bom_list.length === 0)) {
            frappe.call({
                method: 'medo_compliance.weighing_module.api.get_weighing_items',
                args: { job_card_name: frm.doc.name },
                callback: (r) => {
                    if (r.message && r.message.length > 0) {
                        frm.reload_doc();
                    }
                }
            });
        }
    }
});

class WeighingModal {
    constructor(context) {
        // Accept either a Job Card form (the Job Card "Start Weighing" button, backward-compatible)
        // or a plain context {job_card, work_order, on_complete} so the console also runs inside the
        // Dispensing Station page, decoupled from any form.
        //
        // Shell: with context.container the console renders INTO that element (the queue page's
        // right panel — no popup, survives in-page); without it, the legacy frappe Dialog shell
        // is used. context.on_exit fires when the panel closes (back-to-queue).
        this.container = (context && context.container) || null;
        this.on_exit = (context && context.on_exit) || null;
        if (context && context.doc) {                 // a Frappe form (Job Card "Start Weighing")
            this.frm = context;
            this.job_cards = [{ job_card: context.doc.name, work_order: context.doc.work_order }];
        } else if (context && context.job_cards) {    // campaign: many WOs, weighed material-major
            this.frm = null;
            this.job_cards = context.job_cards;
            this.on_complete = context.on_complete || null;
        } else {                                       // single-WO context
            this.frm = null;
            this.job_cards = [{ job_card: (context || {}).job_card, work_order: (context || {}).work_order }];
            this.on_complete = (context || {}).on_complete || null;
        }
        this.campaign = this.job_cards.length > 1;
        // First WO kept for single-WO compatibility + the dialog header.
        this.job_card = (this.job_cards[0] || {}).job_card;
        this.work_order = (this.job_cards[0] || {}).work_order;
        this.items = [];
        this.current_item_idx = 0;
        this.ws = null;
        this.current_weight = 0;
        this.is_stable = false;
        this.scale_connected = false;
        this.tolerance_percent = 1.0; // Default 1% tolerance (overridden per material from BOM)
        this.narcotic_approved = {};  // item_code -> Signature Log name (second-operator e-sig)
        this.scales = [];             // active Weighing Scale Configuration Entry records
        this.selected_scale = null;   // {name, balance_name, lower_bound, upper_bound, uom}
        this.started_at = frappe.datetime.now_datetime();  // operation start (opening the station)

        // Always load items from API to ensure we have latest data
        this.loadItemsAndInit();
    }

    // Helper to find elements within the active shell (panel container or dialog).
    $el(id) {
        if (this.container) {
            return $(this.container).find('#' + id)[0];
        }
        if (this.dialog && this.dialog.$wrapper) {
            return this.dialog.$wrapper.find('#' + id)[0];
        }
        return document.getElementById(id);
    }

    loadItemsAndInit() {
        // Fetch the materials for every selected WO and tag each row with its own job_card /
        // work_order, then order MATERIAL-MAJOR (same material across WOs grouped together). A
        // single-WO session is just the degenerate case of one job card.
        frappe.dom.freeze(__('Loading items...'));
        const calls = this.job_cards.map((jc) => new Promise((resolve) => {
            frappe.call({
                method: 'medo_compliance.weighing_module.api.get_weighing_items',
                // job_card may be null (Dispensing Queue bypass) -> the server builds the list
                // straight from the Work Order.
                args: { job_card_name: jc.job_card || null, work_order: jc.work_order },
                callback: (r) => resolve((r.message || []).map((it) =>
                    Object.assign({}, it, { job_card: jc.job_card || null, work_order: jc.work_order }))),
                error: () => resolve([]),
            });
        }));
        Promise.all(calls).then((results) => {
            frappe.dom.unfreeze();
            const all = [].concat.apply([], results);
            // material-major: by item_code, then by work order
            all.sort((a, b) => (a.item_code === b.item_code
                ? ((a.work_order || '') < (b.work_order || '') ? -1 : 1)
                : (a.item_code < b.item_code ? -1 : 1)));
            // dispensed = cumulative already issued to WIP for this material (resume-safe): the max of
            // the Job Card's recorded weighed total and the Work Order's transferred qty. Multi-batch
            // weighs one line in passes, so this grows drum-by-drum until it reaches the target.
            this.items = all.map((it) => Object.assign(it, {
                dispensed: Math.max(wflt(it.weighted_qty), wflt(it.transferred_qty)),
            }));
            if (this.items.length) {
                this.init_dialog();
                this.connect_scale();
            } else {
                frappe.msgprint(__('No items to weigh. Please ensure the Work Order(s) have required items.'));
            }
        }).catch((err) => {
            frappe.dom.unfreeze();
            frappe.msgprint(__('Failed to load items: {0}', [(err && err.message) || 'Unknown error']));
        });
    }

    init_dialog() {
        // Set global reference early for onclick handlers
        window.weighingModal = this;

        // Title carries the Work Order so the operator always sees what they are dispensing
        // (spec: "the system should show the header with the details").
        const wos = [...new Set(this.job_cards.map((j) => j.work_order).filter(Boolean))];
        const title = wos.length === 1
            ? __('Weighing Station — {0}', [wos[0]])
            : (wos.length > 1 ? __('Weighing Station — Campaign ({0} WOs)', [wos.length]) : __('Weighing Station'));

        if (this.container) {
            this._init_panel_shell(title);
        } else {
            this._init_dialog_shell(title);
        }
        this._install_unload_guard();

        // Wait for DOM to be ready before rendering
        setTimeout(() => {
            this.load_scales();
            this.render_items_list();
            this.select_item(0);
            this.render_meter(0);
        }, 150);
    }

    _init_dialog_shell(title) {
        // The Accept button lives in the console body (next to the meter) in both shells.
        this.dialog = new frappe.ui.Dialog({
            title: title,
            size: 'extra-large',
            fields: this.get_dialog_fields(),
            secondary_action_label: __('Close'),
            secondary_action: () => this.close_shell(),
        });
        this.dialog.show();
    }

    _init_panel_shell(title) {
        // In-page shell (queue right panel): no popup — a sticky header with Back + Accept,
        // and the same console body rendered into the container.
        const $c = $(this.container).empty();
        $c.html(`
            <div class="ws-panel">
                <div class="ws-panel-head">
                    <button class="btn btn-sm btn-default ws-back">← ${__('Back to Queue')}</button>
                    <div class="ws-panel-title">${frappe.utils.escape_html(title)}</div>
                </div>
                <div class="ws-panel-body">${this.get_weighing_html()}</div>
            </div>`);
        $c.find('.ws-back').on('click', () => this.close_shell());
    }

    close_shell() {
        // Close the active shell: disconnect the scale, drop the unload guard, and either
        // hide the dialog or clear the panel (notifying the host page via on_exit).
        this.disconnect_scale();
        this._remove_unload_guard();
        if (this.container) {
            $(this.container).empty();
            if (this.on_exit) this.on_exit();
        } else if (this.dialog) {
            this.dialog.hide();
        }
    }

    // Refresh/navigation guard while a weighing session is open: accepted passes are durable
    // (each posts its own Stock Entry), but an un-accepted reading and the operator's place
    // in the session are not — warn before the page unloads.
    _install_unload_guard() {
        if (this._unload_handler) return;
        this._unload_handler = (e) => { e.preventDefault(); e.returnValue = ''; };
        window.addEventListener('beforeunload', this._unload_handler);
    }

    _remove_unload_guard() {
        if (this._unload_handler) {
            window.removeEventListener('beforeunload', this._unload_handler);
            this._unload_handler = null;
        }
    }

    get_dialog_fields() {
        return [
            {
                fieldtype: 'HTML',
                fieldname: 'weighing_layout',
                options: this.get_weighing_html()
            }
        ];
    }

    get_weighing_html() {
        return `
        <div class="weighing-container" style="display: flex; gap: 16px; min-height: 460px;">
            <!-- Left: material progress list -->
            <div class="items-panel" style="width: 300px; border-right: 1px solid #d1d5db; padding-right: 16px;">
                <h5 style="margin-bottom: 12px; font-weight: 600;">${__('Items to Weigh')}</h5>
                <div id="items-list" style="max-height: 520px; overflow-y: auto;"></div>
            </div>

            <!-- Main: setup bar, meter, readout, Accept -->
            <div class="gauge-panel" style="flex: 1; min-width: 0; padding: 0 4px;">
                <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; text-align: left;">
                    <div id="current-item-info" style="min-width: 0;">
                        <div style="font-size: 15px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">
                            <span id="item-name">-</span>
                            <span style="color: #6b7280; font-weight: 400;">&nbsp;·&nbsp;<span id="item-code">-</span></span>
                        </div>
                        <div style="font-size: 12px; color: #374151; margin-top: 2px;">
                            <span id="item-wo" style="font-weight: 600;"></span><span id="item-plan" style="color: #6b7280;"></span>
                        </div>
                    </div>
                    <div id="scale-status" style="flex-shrink: 0;">
                        <span class="indicator-pill red">${__('Scale Disconnected')}</span>
                    </div>
                </div>

                <!-- Setup bar: scan-first, then batch + scale -->
                <div class="ws-setup" style="display: flex; gap: 10px; margin: 12px 0 2px; text-align: left; align-items: flex-end;">
                    <div style="flex: 1.5; min-width: 0;">
                        <label class="control-label" style="font-size: 11px;">${__('Scan Container')}</label>
                        <input type="text" id="container-scan" class="form-control" placeholder="${__('Scan label / batch…')}"
                               style="height: 40px;"
                               onchange="weighingModal.scan_container()"
                               onkeydown="if(event.key==='Enter'){event.preventDefault();weighingModal.scan_container();}">
                    </div>
                    <div style="flex: 1.2; min-width: 0;">
                        <label class="control-label" style="font-size: 11px;">${__('Batch (FEFO)')}</label>
                        <select id="batch-select" class="form-control" style="height: 40px;">
                            <option value="">${__('Select Batch…')}</option>
                        </select>
                    </div>
                    <div style="flex: 1; min-width: 0;">
                        <label class="control-label" style="font-size: 11px;">${__('Scale')}</label>
                        <select id="scale-select" class="form-control" style="height: 40px;" onchange="weighingModal.on_scale_change()">
                            <option value="">${__('Select Scale…')}</option>
                        </select>
                    </div>
                </div>
                <div style="display: flex; gap: 10px; text-align: left; margin-bottom: 4px;">
                    <small id="batch-info" style="flex: 2.7; color: #6b7280;"></small>
                    <small id="scale-capacity-info" style="flex: 1; color: #6b7280;"></small>
                </div>

                <div style="text-align: center;">
                    <div id="gauge-container" style="max-width: 430px; margin: 10px auto 0;">
                        <div id="tol-status" style="font-size: 12px; font-weight: 700; letter-spacing: .4px; color: #9ca3af; margin-bottom: 6px; min-height: 16px;">—</div>
                        <div id="tol-bar" style="position: relative; height: 26px; border-radius: 13px; background: #e5e7eb;">
                            <div id="tol-marker" style="position: absolute; top: -5px; bottom: -5px; width: 3px; background: #111827; border-radius: 2px; left: 0; box-shadow: 0 0 2px rgba(0,0,0,.45); transition: left .1s;"></div>
                        </div>
                        <!-- Accept limits pinned under the edges of the green band (FAL feedback #9). -->
                        <div id="tol-ticks" style="position: relative; height: 16px; font-size: 11px; color: #15803d; font-weight: 600; margin-top: 4px;">
                            <span id="tol-lo" style="position: absolute; transform: translateX(-100%); white-space: nowrap; padding-right: 3px;">–</span>
                            <span id="tol-hi" style="position: absolute; white-space: nowrap; padding-left: 3px;">–</span>
                        </div>
                        <div style="font-size: 12px; color: #374151; margin-top: 2px;">
                            <span id="tol-target" style="font-weight: 700;">–</span>
                            <span id="tol-range" style="color: #6b7280; margin-left: 6px;"></span>
                        </div>
                        <div id="tol-delta" style="font-size: 13px; font-weight: 600; margin-top: 6px; min-height: 18px; color: #6b7280;"></div>
                    </div>

                    <!-- One readout line: weight (colored by tolerance state) + unit + stability -->
                    <div id="weight-display" style="margin-top: 8px; display: flex; align-items: baseline; justify-content: center; gap: 8px;">
                        <span id="weight-value" style="font-size: 36px; font-weight: 700; font-family: monospace; font-variant-numeric: tabular-nums;">0.000</span>
                        <span id="weight-unit" style="font-size: 16px; color: #6b7280;">kg</span>
                        <span id="stability-indicator"><span class="indicator-pill grey">${__('Waiting...')}</span></span>
                    </div>

                    <!-- Primary action at the point of attention -->
                    <button id="ws-accept-main" class="btn btn-primary" disabled
                            style="width: 100%; max-width: 430px; height: 48px; font-size: 16px; font-weight: 600; margin-top: 10px; opacity: .5;"
                            onclick="weighingModal.accept_weight()">${__('Accept Weight')}</button>
                    <div id="ws-accept-reason" style="font-size: 11.5px; color: #9ca3af; min-height: 16px; margin-top: 4px;"></div>

                    <!-- Secondary actions -->
                    <div class="ws-secondary" style="display: flex; gap: 8px; justify-content: center; flex-wrap: wrap; margin-top: 8px;">
                        <button class="btn btn-default btn-sm" style="min-height: 34px;" onclick="weighingModal.tare_scale()"><i class="fa fa-undo"></i> ${__('Tare')}</button>
                        <button class="btn btn-default btn-sm" style="min-height: 34px;" onclick="weighingModal.zero_scale()"><i class="fa fa-circle-o"></i> ${__('Zero')}</button>
                        <button class="btn btn-default btn-sm" style="min-height: 34px;" onclick="weighingModal.reconnect_scale()"><i class="fa fa-refresh"></i> ${__('Reconnect')}</button>
                        <button class="btn btn-default btn-sm" style="min-height: 34px;" onclick="weighingModal.toggle_manual_entry()"><i class="fa fa-keyboard-o"></i> ${__('Manual')}</button>
                        <button class="btn btn-default btn-sm" style="min-height: 34px;" onclick="weighingModal.print_label()"><i class="fa fa-print"></i> ${__('Print Label')}</button>
                        <button class="btn btn-default btn-sm" style="min-height: 34px;" onclick="weighingModal.skip_item()">${__('Skip Item')}</button>
                    </div>
                    <div id="manual-entry-row" style="display: none; margin: 10px auto 0; max-width: 320px;">
                        <div style="display: flex; gap: 8px;">
                            <input type="number" id="manual-weight" class="form-control" step="0.001" placeholder="0.000" style="height: 40px;">
                            <button class="btn btn-default" style="min-height: 40px;" onclick="weighingModal.use_manual_weight()">${__('Use')}</button>
                        </div>
                        <small style="color: #6b7280;">${__('Manual entry — exception path when the scale link is down.')}</small>
                    </div>
                </div>
            </div>
        </div>
        `;
    }

    render_items_list() {
        const container = this.$el('items-list');
        if (!container) {
            console.error('items-list container not found!');
            return;
        }

        // Progress list: glyph + name + thin progress bar per material; completed rows sink
        // to the bottom (stable order otherwise) so the remaining work reads top-down.
        const order = this.items.map((item, idx) => ({ item, idx }));
        order.sort((a, b) => (this.item_done(a.item) ? 1 : 0) - (this.item_done(b.item) ? 1 : 0));

        container.innerHTML = order.map(({ item, idx }) => {
            const isActive = idx === this.current_item_idx;
            const dispensed = this.item_dispensed(item);
            const done = this.item_done(item);
            const partial = dispensed > 0 && !done;
            const color = done ? '#10b981' : (isActive ? '#3b82f6' : (partial ? '#f59e0b' : '#9ca3af'));
            const glyph = done ? '✓' : (isActive ? '⚖' : (partial ? '◔' : '○'));
            const pct = Math.max(0, Math.min(100, wflt(item.qty) > 0 ? (dispensed / wflt(item.qty)) * 100 : 0));

            return `
            <div class="item-row" data-idx="${idx}"
                 style="padding: 8px 10px; margin-bottom: 6px; border-radius: 6px; cursor: pointer;
                        background: ${isActive ? '#eff6ff' : '#fff'};
                        border: 1px solid ${isActive ? '#3b82f6' : '#e5e7eb'}; border-left: 4px solid ${color};
                        ${done ? 'opacity: .65;' : ''}"
                 onclick="weighingModal.select_item(${idx})">
                <div style="display: flex; align-items: center; gap: 8px;">
                    <span style="color: ${color}; font-size: 14px; width: 16px; text-align: center;">${glyph}</span>
                    <div style="flex: 1; min-width: 0;">
                        <div style="font-weight: 600; font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">${item.item_name || item.item_code}</div>
                        <div style="font-size: 10.5px; color: #6b7280;">${item.item_code}${this.campaign ? ` · <b>${item.work_order}</b>` : ''}</div>
                    </div>
                    <div style="font-size: 11px; color: ${done ? '#10b981' : '#374151'}; white-space: nowrap;">
                        ${wflt(dispensed, 3)}<span style="color:#9ca3af;">/${wflt(item.qty, 3)}</span>
                    </div>
                </div>
                <div style="height: 4px; border-radius: 2px; background: #e5e7eb; margin-top: 6px;">
                    <div style="height: 4px; border-radius: 2px; width: ${pct}%; background: ${color}; transition: width .2s;"></div>
                </div>
            </div>
            `;
        }).join('');

        // Store reference for external access
        window.weighingModal = this;
    }

    select_item(idx) {
        if (idx < 0 || idx >= this.items.length) return;

        this.current_item_idx = idx;
        const item = this.items[idx];

        // Per-material Dispensing Tolerance (%) from the BOM drives the gauge limits.
        this.tolerance_percent = wflt(item.tolerance) || 1.0;

        // Update item info display
        const itemNameEl = this.$el('item-name');
        const itemCodeEl = this.$el('item-code');
        const itemWoEl = this.$el('item-wo');
        if (itemNameEl) itemNameEl.textContent = item.item_name || item.item_code;
        if (itemCodeEl) itemCodeEl.textContent = item.item_code;
        if (itemWoEl) itemWoEl.textContent = item.work_order || '';
        // Multi-batch plan guidance: the WO's planned lots for this material (weigh drum by drum).
        const itemPlanEl = this.$el('item-plan');
        if (itemPlanEl) {
            const lots = item.planned_lots || [];
            itemPlanEl.textContent = lots.length > 1
                ? ' · ' + __('planned: {0}', [lots.map((l) => `${l.batch_no} (${wflt(l.qty, 3)})`).join(' · ')])
                : '';
        }
        // Scan-first flow: ready for the next container the moment a material is selected.
        const scanEl = this.$el('container-scan');
        if (scanEl) setTimeout(() => scanEl.focus(), 60);

        // Multi-batch: this material is weighed in PASSES (one per drum). The pass target is what's
        // still needed (remaining = required − already dispensed); once batches load it is capped to
        // the selected drum's available qty (update_pass_target). Provisional = remaining until then.
        if (item.dispensed == null) item.dispensed = Math.max(wflt(item.weighted_qty), wflt(item.transferred_qty));
        const target = Math.max(0, wflt(item.qty, 3) - wflt(item.dispensed, 3));
        this.pass_target = target;
        this.pass_available = null;   // re-derived from the selected drum once batches load
        const min_qty = target * (1 - this.tolerance_percent / 100);
        const max_qty = target * (1 + this.tolerance_percent / 100);

        void min_qty; void max_qty;  // bounds shown on the meter itself (lo/target/hi + delta)

        // Redraw the tolerance meter for this item's target/tolerance (keeps any current reading)
        this.render_meter(this.current_weight || 0);

        // Load batches for this item — scoped to what THIS work order reserved in the weighing room.
        this.load_batches(item.item_code, item.warehouse, item.work_order);

        // Highlight in list
        this.render_items_list();
    }

    load_scales() {
        const select = this.$el('scale-select');
        frappe.call({
            method: 'medo_compliance.weighing_module.api.get_weighing_scales',
            callback: (r) => {
                this.scales = r.message || [];
                if (!select) return;
                select.innerHTML = '<option value="">Select Scale...</option>';
                this.scales.forEach(s => {
                    const opt = document.createElement('option');
                    opt.value = s.name;
                    const range = `${wflt(s.lower_bound, 3)}–${wflt(s.upper_bound, 3)} ${s.uom_in_display || ''}`.trim();
                    opt.textContent = `${s.balance_name || s.name} (${range})`;
                    select.appendChild(opt);
                });
            }
        });
    }

    on_scale_change() {
        const select = this.$el('scale-select');
        const info = this.$el('scale-capacity-info');
        this.selected_scale = (this.scales || []).find(s => s.name === (select && select.value)) || null;
        if (info) {
            info.textContent = this.selected_scale
                ? __('Capacity: {0} – {1} {2}', [
                    wflt(this.selected_scale.lower_bound, 3), wflt(this.selected_scale.upper_bound, 3),
                    this.selected_scale.uom_in_display || ''])
                : '';
        }
    }

    // Spec: the scale is chosen by the quantities to dispense; if it cannot accept the
    // material's qty, the system errors and asks to change scale. Skipped entirely when no
    // scales are configured (Weighing Scale Configuration Entry).
    check_scale_capacity(item) {
        if (!this.scales || this.scales.length === 0) return true;
        const s = this.selected_scale;
        if (!s) {
            frappe.msgprint(__('Please select a weighing scale first.'));
            return false;
        }
        const target = wflt(item.qty);
        const upper = wflt(s.upper_bound), lower = wflt(s.lower_bound);
        const name = s.balance_name || s.name;
        if (upper > 0 && target > upper) {
            frappe.msgprint(__('Scale "{0}" has a maximum capacity of {1}, but {2} requires {3}. Please select a scale with a higher capacity.', [name, upper, item.item_code, target]));
            return false;
        }
        if (lower > 0 && target < lower) {
            frappe.msgprint(__('Scale "{0}" has a minimum of {1}, but {2} requires only {3}. Please select a scale with a lower minimum.', [name, lower, item.item_code, target]));
            return false;
        }
        return true;
    }

    scan_container() {
        // The dispensing scan gate: resolve the scanned label/batch, verify it's the right
        // material and that its (per-container) status is usable, then select that batch.
        const item = this.items[this.current_item_idx];
        const input = this.$el('container-scan');
        const code = input ? (input.value || '').trim() : '';
        if (!code) return;
        frappe.call({
            method: 'medo_compliance.controller.label_tracker.validate_dispense_scan',
            args: { code: code, item_code: item.item_code },
            callback: (r) => {
                const res = r.message || {};
                if (res.ok && res.batch) {
                    const sel = this.$el('batch-select');
                    if (sel) {
                        if (!Array.from(sel.options).some(o => o.value === res.batch)) {
                            const opt = document.createElement('option');
                            opt.value = res.batch;
                            opt.textContent = res.batch;
                            sel.appendChild(opt);
                        }
                        sel.value = res.batch;
                    }
                    frappe.show_alert({
                        message: __('Container OK: {0}{1}', [res.batch, res.status ? ' (' + res.status + ')' : '']),
                        indicator: 'green'
                    });
                } else {
                    frappe.msgprint({
                        title: __('Cannot dispense this container'),
                        message: res.message || __('Invalid container'),
                        indicator: 'red'
                    });
                }
                if (input) input.value = '';
            }
        });
    }

    load_batches(item_code, warehouse, work_order) {
        const select = this.$el('batch-select');
        if (!select) return;
        select.innerHTML = '<option value="">Loading...</option>';

        frappe.call({
            method: 'medo_compliance.weighing_module.api.get_batch_suggestions',
            args: {
                item_code: item_code,
                // When this WO has reserved material in the weighing room, only those batches are
                // returned (scoped to the WO); otherwise usable-status stock in the warehouse. FEFO.
                warehouse: warehouse || null,
                work_order: work_order || null
            },
            callback: (r) => {
                this.current_batches = r.message || [];
                select.innerHTML = '<option value="">Select Batch...</option>';
                if (this.current_batches.length > 0) {
                    this.current_batches.forEach(batch => {
                        const option = document.createElement('option');
                        option.value = batch.name;
                        option.textContent = `${batch.name} - Exp: ${batch.expiry_date || 'N/A'} - Qty: ${wflt(batch.batch_qty, 2)}`;
                        select.appendChild(option);
                    });
                    // Auto-select first batch (FEFO). Changing the drum re-computes this pass's target
                    // (min of what's still needed and what the chosen drum holds) and redraws the meter.
                    select.value = this.current_batches[0].name;
                    select.onchange = () => {
                        this.update_pass_target();
                        this.render_meter(this.current_weight || 0);
                        this.show_batch_info();
                    };
                    this.show_batch_info();
                    this.update_pass_target();
                    this.render_meter(this.current_weight || 0);
                } else {
                    select.innerHTML = '<option value="">No batches available</option>';
                    this.current_batches = [];
                    this.update_pass_target();
                }
            }
        });
    }

    show_batch_info() {
        const sel = this.$el('batch-select');
        const info = this.$el('batch-info');
        if (!sel || !info) return;
        const b = (this.current_batches || []).find((x) => x.name === sel.value);
        info.textContent = b ? `Available: ${wflt(b.batch_qty, 3)} | Expiry: ${b.expiry_date || 'N/A'}` : '';
    }

    // Self-contained tolerance meter (no external gauge library, so it works offline / under CSP):
    // a red | green | red bar with a marker at the current weight and a big UNDER / IN TOLERANCE /
    // Cumulative qty already dispensed (issued to WIP) for an item, across weighing passes.
    item_dispensed(item) {
        return Math.max(wflt(item.dispensed || 0), wflt(item.weighted_qty || 0), wflt(item.transferred_qty || 0));
    }

    // A material is DONE once its dispensed total reaches the lower tolerance bound of the target
    // (the weighed sum is routinely a hair under target within ± the per-material tolerance).
    item_done(item) {
        const tol = (wflt(item.tolerance) || this.tolerance_percent || 1) / 100;
        const d = this.item_dispensed(item);
        return d > 0 && d + 1e-6 >= wflt(item.qty, 3) * (1 - tol);
    }

    // The target for the CURRENT weighing pass = the smaller of what's still needed (remaining) and
    // what the selected drum actually holds (a drum can't yield more than its available qty). This is
    // what makes the meter read sensibly when 45 kg is dispensed as 25 + 20 from two drums.
    update_pass_target() {
        const item = this.items[this.current_item_idx];
        if (!item) { this.pass_target = 0; return; }
        const remaining = Math.max(0, wflt(item.qty, 3) - this.item_dispensed(item));
        const sel = this.$el('batch-select');
        const b = (this.current_batches || []).find((x) => x.name === (sel && sel.value));
        const avail = b ? wflt(b.available_qty != null ? b.available_qty : b.batch_qty, 3) : 0;
        this.pass_target = (avail > 0) ? Math.min(remaining, avail) : remaining;
        if (!(this.pass_target > 0)) this.pass_target = remaining;
        // What this drum/room actually holds for the WO: an in-tolerance weigh above it can't be
        // issued (negative stock), so the accept band is capped at it (FAL #11).
        this.pass_available = avail > 0 ? avail : null;
    }

    // Accept band for the current pass: target ± tolerance, upper bound capped at the qty the
    // weighing room holds for this batch.
    accept_band(target) {
        const tol = (this.tolerance_percent || 0) / 100;
        const min_accept = target * (1 - tol);
        let max_accept = target * (1 + tol);
        const avail = this.pass_available;
        const capped = avail != null && avail < max_accept;
        if (capped) max_accept = Math.max(avail, 0);
        return { min_accept, max_accept, capped, short: capped && avail < min_accept };
    }

    // OVER status. Green = the dispensing tolerance band around the target.
    render_meter(weight) {
        const item = this.items[this.current_item_idx];
        if (!item) return;
        // Weigh against the current PASS target (this drum's share), not the full line requirement.
        const target = wflt(this.pass_target != null ? this.pass_target : item.qty, 3);
        const band = this.accept_band(target);
        const min_accept = band.min_accept, max_accept = band.max_accept;
        const w = wflt(weight, 3);

        // Window: the accept band fills the middle HALF of the bar, with a quarter of red on each
        // side (was ±15% of target, where a ±1% band was a thin sliver). A far-off weight still
        // pegs to the correct red side, and the delta line below says how much to add/remove.
        // Centred on the band (not the target) so a band capped at the room qty stays centred.
        const bandw = max_accept - min_accept;
        const pad = bandw > 0 ? bandw / 2 : (target * 0.05 || 1);
        const lo = Math.max(0, Math.min(min_accept, max_accept) - pad), hi = Math.max(min_accept, max_accept) + pad;
        const span = (hi - lo) || 1;
        const pct = (x) => Math.max(0, Math.min(100, ((x - lo) / span) * 100));
        const gStart = pct(min_accept), gEnd = pct(max_accept);

        const bar = this.$el('tol-bar');
        if (bar) {
            bar.style.background = `linear-gradient(to right,`
                + ` #f6a6a6 0%, #f6a6a6 ${gStart}%,`
                + ` #30b32d ${gStart}%, #30b32d ${gEnd}%,`
                + ` #f6a6a6 ${gEnd}%, #f6a6a6 100%)`;
        }
        const marker = this.$el('tol-marker');
        if (marker) marker.style.left = `calc(${pct(w)}% - 1.5px)`;

        const status = this.$el('tol-status');
        let state_color = '#9ca3af';
        {
            let label;
            if (!(w > 0)) { label = '—'; state_color = '#9ca3af'; }
            else if (w < min_accept) { label = `▼ ${__('UNDER')}`; state_color = '#dc2626'; }
            else if (w > max_accept) { label = `▲ ${__('OVER')}`; state_color = '#dc2626'; }
            else { label = `✓ ${__('IN TOLERANCE')}`; state_color = '#16a34a'; }
            if (status) { status.textContent = label; status.style.color = state_color; }
        }
        // The number operators actually pour to: distance to target, colored by state.
        const deltaEl = this.$el('tol-delta');
        if (deltaEl) {
            const unit = item.uom || 'kg';
            if (!(w > 0)) { deltaEl.textContent = ''; }
            else if (w < min_accept) { deltaEl.textContent = __('Add {0} {1} to reach target', [wflt(target - w, 3), unit]); deltaEl.style.color = '#b45309'; }
            else if (w > max_accept) { deltaEl.textContent = __('Over target by {0} {1}', [wflt(w - target, 3), unit]); deltaEl.style.color = '#dc2626'; }
            else { deltaEl.textContent = __('On target ({0}{1} {2})', [w >= target ? '+' : '−', wflt(Math.abs(w - target), 3), unit]); deltaEl.style.color = '#16a34a'; }
        }
        // Color the readout digits by the same state — the size no longer has to carry the signal.
        const wvEl = this.$el('weight-value');
        if (wvEl) wvEl.style.color = (w > 0) ? state_color : '#111827';
        // Show the ACCEPTED range (the green band), not the display-window edges: the old labels
        // printed target ±15% (e.g. 1.24 – 1.68 for 1.458), which read as the tolerance.
        const unit = item.uom || 'kg';
        const lp = this.$el('tol-lo'), tp = this.$el('tol-target'), hp = this.$el('tol-hi');
        const rp = this.$el('tol-range');
        if (lp) { lp.textContent = wflt(min_accept, 3).toFixed(3); lp.style.left = `${gStart}%`; }
        if (hp) { hp.textContent = wflt(max_accept, 3).toFixed(3); hp.style.left = `${gEnd}%`; }
        if (tp) tp.textContent = __('Target {0} {1}', [wflt(target, 3).toFixed(3), unit]);
        if (rp) {
            const tol_abs = wflt(target * (this.tolerance_percent || 0) / 100, 3).toFixed(3);
            rp.textContent = __('· Accept {0} – {1} {2} · Tol ±{3}% (±{4} {2})', [
                wflt(min_accept, 3).toFixed(3), wflt(max_accept, 3).toFixed(3), unit,
                wflt(this.tolerance_percent || 0, 2), tol_abs]);
            if (band.capped) {
                rp.textContent += ' · ' + (band.short
                    ? __('only {0} {1} in the weighing room — move more from staging', [wflt(this.pass_available, 3).toFixed(3), unit])
                    : __('max {0} {1} = qty in the weighing room', [wflt(max_accept, 3).toFixed(3), unit]));
                rp.style.color = band.short ? '#dc2626' : '#b45309';
            } else {
                rp.style.color = '#6b7280';
            }
        }

        // Enable "Accept Weight" only while the reading is within the tolerance band (spec).
        this.set_accept_enabled(weight > 0 && weight >= min_accept && weight <= max_accept);
    }

    set_accept_enabled(enabled) {
        // The in-body Accept under the meter is THE accept in both shells; the disabled
        // reason is visible text (no hover tooltips for gloved operators).
        const btn = this.$el('ws-accept-main');
        if (btn) {
            btn.disabled = !enabled;
            btn.style.opacity = enabled ? '' : '0.5';
            btn.style.cursor = enabled ? '' : 'not-allowed';
        }
        const reason = this.$el('ws-accept-reason');
        if (reason) reason.textContent = enabled ? '' : __('Outside tolerance — add or remove material to enable Accept.');
    }

    toggle_manual_entry() {
        const row = this.$el('manual-entry-row');
        if (row) row.style.display = (row.style.display === 'none' || !row.style.display) ? 'block' : 'none';
    }

    connect_scale() {
        const ws_url = 'ws://localhost:8765';

        try {
            this.ws = new WebSocket(ws_url);

            this.ws.onopen = () => {
                this.scale_connected = true;
                this.update_scale_status(true);
                // Request connection to scale
                this.ws.send(JSON.stringify({ command: 'connect' }));
            };

            this.ws.onmessage = (event) => {
                const data = JSON.parse(event.data);
                this.handle_scale_message(data);
            };

            this.ws.onerror = (error) => {
                console.error('WebSocket error:', error);
                this.scale_connected = false;
                this.update_scale_status(false);
            };

            this.ws.onclose = () => {
                this.scale_connected = false;
                this.update_scale_status(false);
            };
        } catch (e) {
            console.error('Failed to connect to scale:', e);
            this.update_scale_status(false);
        }
    }

    handle_scale_message(data) {
        if (data.type === 'weight') {
            this.current_weight = data.value;
            this.is_stable = data.stable;
            this.update_weight_display(data.value, data.unit, data.stable);
        } else if (data.type === 'status') {
            this.update_scale_status(data.connected);
        } else if (data.type === 'error') {
            frappe.show_alert({ message: data.message, indicator: 'red' });
        }
    }

    update_weight_display(value, unit, stable) {
        const display = this.$el('weight-value');
        const unitDisplay = this.$el('weight-unit');
        const stabilityIndicator = this.$el('stability-indicator');

        if (display) display.textContent = wflt(value, 3);
        if (unitDisplay) unitDisplay.textContent = unit || 'kg';

        if (stabilityIndicator) {
            if (stable) {
                stabilityIndicator.innerHTML = '<span class="indicator-pill green">Stable</span>';
            } else {
                stabilityIndicator.innerHTML = '<span class="indicator-pill yellow">Stabilizing...</span>';
            }
        }

        // Update the tolerance meter
        this.render_meter(value);

        // Check tolerance
        this.check_tolerance(value);
    }

    check_tolerance(value) {
        const item = this.items[this.current_item_idx];
        if (!item) return;

        const target = wflt(this.pass_target != null ? this.pass_target : item.qty, 3);
        const band = this.accept_band(target);
        const min_qty = band.min_accept, max_qty = band.max_accept;

        const display = this.$el('weight-value');
        if (display) {
            if (value >= min_qty && value <= max_qty) {
                display.style.color = '#10b981'; // Green
            } else {
                display.style.color = '#dc2626'; // Red
            }
        }
    }

    update_scale_status(connected) {
        const status = this.$el('scale-status');
        if (status) {
            if (connected) {
                status.innerHTML = '<span class="indicator-pill green">Scale Connected</span>';
            } else {
                status.innerHTML = '<span class="indicator-pill red">Scale Disconnected</span>';
            }
        }
    }

    disconnect_scale() {
        if (this.ws) {
            this.ws.close();
            this.ws = null;
        }
    }

    reconnect_scale() {
        this.disconnect_scale();
        setTimeout(() => this.connect_scale(), 500);
    }

    tare_scale() {
        if (this.ws && this.scale_connected) {
            this.ws.send(JSON.stringify({ command: 'tare' }));
        }
    }

    zero_scale() {
        if (this.ws && this.scale_connected) {
            this.ws.send(JSON.stringify({ command: 'zero' }));
        }
    }

    use_manual_weight() {
        const input = this.$el('manual-weight');
        if (!input) return;
        const value = parseFloat(input.value);
        if (!isNaN(value) && value >= 0) {
            this.current_weight = value;
            this.is_stable = true;
            this.update_weight_display(value, 'kg', true);
        }
    }

    require_narcotic_signature(item, onApproved) {
        // Second operator (a Narcotic Approver other than the dispensing operator) must
        // confirm material/qty/WO and re-authenticate. Records an auditable Signature Log.
        frappe.call({
            method: 'medo_compliance.weighing_module.api.get_narcotic_approver_users',
            callback: (r) => {
                const approvers = (r.message || []).filter(u => u !== frappe.session.user);
                if (!approvers.length) {
                    frappe.msgprint(__('No second Narcotic Approver is available to authorise this dispensing.'));
                    return;
                }
                const d = new frappe.ui.Dialog({
                    title: __('Narcotic Dispensing — Second-Operator Signature'),
                    fields: [
                        { fieldtype: 'HTML', options: `<p>${__('Confirm material <b>{0}</b>, qty <b>{1}</b>, Work Order <b>{2}</b>.', [item.item_code, wflt(item.qty, 3), item.work_order])}</p>` },
                        { fieldtype: 'Link', fieldname: 'approver', label: __('Narcotic Approver'), options: 'User', reqd: 1,
                          get_query: () => ({ filters: { name: ['in', approvers] } }) },
                        { fieldtype: 'Password', fieldname: 'password', label: __('Approver Password (e-signature)'), reqd: 1 },
                    ],
                    primary_action_label: __('Sign & Authorise'),
                    primary_action: (v) => {
                        frappe.call({
                            method: 'medo_compliance.weighing_module.api.record_narcotic_signature',
                            args: {
                                job_card_name: item.job_card || null, item_code: item.item_code,
                                work_order: item.work_order, qty: item.qty,
                                approver_user: v.approver, password: v.password,
                            },
                            callback: (res) => {
                                if (res.message && res.message.ok) {
                                    this.narcotic_approved[this.narcotic_key(item)] = res.message.signature;
                                    d.hide();
                                    frappe.show_alert({ message: __('Narcotic dispensing authorised by {0}', [res.message.approver_name]), indicator: 'green' });
                                    if (onApproved) onApproved();
                                }
                            }
                        });
                    }
                });
                d.show();
            }
        });
    }

    accept_weight() {
        const item = this.items[this.current_item_idx];
        if (!item) return;

        // Fully dispensed already (all drums weighed to within tolerance) -> cannot add more.
        if (this.item_done(item)) {
            frappe.msgprint(__('{0} is already fully dispensed ({1} of {2} {3}) and cannot be re-weighed.',
                [item.item_code, wflt(this.item_dispensed(item), 3), wflt(item.qty, 3), item.uom || 'kg']));
            return;
        }

        // Selected scale must be able to accept this material's quantity.
        if (!this.check_scale_capacity(item)) return;

        const batchSelect = this.$el('batch-select');
        const batch = batchSelect ? batchSelect.value : '';
        if (!batch) {
            frappe.msgprint(__('Please select a batch first.'));
            return;
        }

        // Narcotic materials need a second-operator e-signature before dispensing.
        if (item.narcotic && !this.narcotic_approved[this.narcotic_key(item)]) {
            this.require_narcotic_signature(item, () => this.accept_weight());
            return;
        }

        // Weigh against THIS pass's target (the selected drum's share), not the whole line.
        const target = wflt(this.pass_target != null ? this.pass_target : item.qty, 3);
        const band = this.accept_band(target);
        const min_qty = band.min_accept, max_qty = band.max_accept;

        // Judge the LEDGER-ROUNDED reading, not the raw scale float: the server records
        // flt(reading, item.qty_precision), so gating the raw value lets a boundary reading
        // pass here and then be rejected (or shifted) server-side.
        const prec = (item.qty_precision != null) ? item.qty_precision : 3;
        const candidate = wflt(this.current_weight, prec);

        // Spec ("Interface with the weighing scales"): the operator completes the dispensing only
        // WHEN the quantity is within range. Out-of-tolerance is BLOCKED (no "accept anyway") -- the
        // operator adds/removes material until the meter is green. The Accept button is also disabled
        // out of tolerance (set_accept_enabled), so this is the belt-and-braces server-side guard.
        if (!(candidate >= min_qty && candidate <= max_qty)) {
            frappe.msgprint({
                title: __('Outside tolerance'),
                message: __('Weight {0} kg is outside the allowed range ({1} – {2} kg). Add or remove material until it is within range before accepting.',
                    [wflt(candidate, 3), wflt(min_qty, 3), wflt(max_qty, 3)]),
                indicator: 'red',
            });
            return;
        }
        this.save_weight(item, batch, 'passed', candidate);
    }

    // Per-row identity for the narcotic-approval cache: the Job Card (legacy) or, in the
    // Work-Order-anchored bypass flow where there is no Job Card, the Work Order. A material
    // shared across two campaign WOs is therefore signed once per WO, as required.
    narcotic_key(item) {
        return (item.job_card || item.work_order) + ':' + item.item_code;
    }

    save_weight(item, batch, tolerance_status, candidate) {
        frappe.call({
            method: 'medo_compliance.weighing_module.api.save_weighed_item',
            args: {
                job_card_name: item.job_card || null,
                work_order: item.work_order,
                item_code: item.item_code,
                batch_no: batch,
                weighted_qty: (candidate != null ? candidate : this.current_weight),
                target_qty: item.qty,
                tolerance_status: tolerance_status,
                scale_id: 'MANUAL' // Will be replaced with actual scale ID
            },
            callback: (r) => {
                if (r.message && r.message.success) {
                    const se = r.message.stock_entry;
                    // Per-pass label identity: this container's labels reference ITS dispense
                    // Stock Entry, so a 2nd drum of the same batch is a new label set (not a
                    // false reprint that would supersede the 1st drum's labels).
                    item.last_se = se || null;

                    // Sync from the server's authoritative cumulative dispensed (summed transferred qty),
                    // falling back to a local add if the server didn't return it.
                    item.dispensed = wflt(r.message.transferred_qty != null
                        ? r.message.transferred_qty
                        : this.item_dispensed(item) + this.current_weight, 3);
                    item.weighted_qty = wflt(r.message.weighted_qty != null ? r.message.weighted_qty : item.dispensed, 3);
                    item.transferred_qty = item.dispensed;

                    const done = this.item_done(item);
                    this.render_items_list();

                    const remaining = Math.max(0, wflt(item.qty, 3) - item.dispensed);
                    frappe.show_alert({
                        message: done
                            ? (se ? __('{0} complete — Material Transfer {1} posted.', [item.item_code, se]) : __('{0} complete.', [item.item_code]))
                            : __('Pass saved — {0}: {1} of {2} {3} dispensed, {4} remaining. Weigh the next drum.',
                                [item.item_code, wflt(item.dispensed, 3), wflt(item.qty, 3), item.uom || 'kg', wflt(remaining, 3)]),
                        indicator: done ? 'green' : 'blue'
                    }, done ? 5 : 7);

                    // Each pass dispenses one container — offer its label now (the full WO set
                    // also prints when weighing completes, skipping containers labelled here).
                    // Bind THIS pass's values: by the time the operator answers, the console has
                    // already moved on to the next drum/material and cleared the reading.
                    if (se) frappe.confirm(__('Print weighing label for this container?'),
                        () => this._do_print_label(item, batch, null, se, candidate), () => {});

                    if (done) {
                        // Advance to the next material still needing weighing (skip finished ones).
                        const next = this.items.findIndex((it, i) => i !== this.current_item_idx && !this.item_done(it));
                        if (next >= 0) this.select_item(next);
                        else this.check_weighing_complete();
                    } else {
                        // Same material, next drum: clear the reading and reload the (now smaller) reserved
                        // drum set — the just-consumed batch drops out as its reservation is drawn down.
                        this.current_weight = 0;
                        const wv = this.$el('weight-value'); if (wv) wv.textContent = '0.000';
                        this.select_item(this.current_item_idx);
                    }
                } else {
                    frappe.msgprint(__('Failed to save weight: {0}', [(r.message && r.message.error) || 'Unknown error']));
                }
            }
        });
    }

    skip_item() {
        if (this.current_item_idx < this.items.length - 1) {
            this.select_item(this.current_item_idx + 1);
        }
    }

    print_label() {
        const item = this.items[this.current_item_idx];
        const batchSelect = this.$el('batch-select');
        const batch = batchSelect ? batchSelect.value : '';

        // Reprint control: if a label set already exists for this material, require a reason.
        // Set identity = THIS pass's dispense Stock Entry when known (each drum is its own
        // set), else the Job Card (legacy) / Work Order (bypass).
        const ref_dt = item.last_se ? 'Stock Entry' : (item.job_card ? 'Job Card' : 'Work Order');
        const ref_dn = item.last_se || item.job_card || item.work_order;
        frappe.call({
            method: 'medo_compliance.controller.label_tracker.has_active_labels',
            args: { reference_doctype: ref_dt, reference_name: ref_dn, label_type: 'Weighing', batch: batch },
            callback: (r) => {
                if (r.message) {
                    frappe.prompt(
                        [{ fieldtype: 'Small Text', fieldname: 'reason', label: __('Reprint Reason'), reqd: 1 }],
                        (v) => this._do_print_label(item, batch, v.reason),
                        __('Reprint Weighing Label'), __('Reprint')
                    );
                } else {
                    this._do_print_label(item, batch, null);
                }
            }
        });
    }

    _do_print_label(item, batch, reprint_reason, stock_entry, weighed_qty) {
        // Records the label set through the Label Tracker (audited + reprint-controlled),
        // then opens the print preview. `stock_entry`/`weighed_qty` pin a specific pass; the
        // server takes item, batch, qty, weigher and time from that posted entry.
        frappe.call({
            method: 'medo_compliance.weighing_module.api.print_weighing_label',
            args: {
                job_card_name: item.job_card || null,
                work_order: item.work_order,
                stock_entry: stock_entry || item.last_se || null,
                item_code: item.item_code,
                batch_no: batch,
                weighted_qty: (weighed_qty != null ? weighed_qty : this.current_weight),
                reprint_reason: reprint_reason || null
            },
            callback: (r) => {
                if (!r.message) return;
                const n = (r.message.labels || []).length;
                frappe.show_alert({ message: __('{0} weighing label(s) recorded', [n]), indicator: 'green' });
                this.open_print_html(r.message.print_html);
            }
        });
    }

    open_print_html(html, win) {
        // Open the rendered labels (from the ledger) for printing. `win` = a window already
        // opened inside the user's click (pop-up-blocker safe); otherwise open one now.
        if (!html) { if (win) win.close(); return; }
        const w = win || window.open('', '_blank');
        if (w) { w.document.write(html); w.document.close(); }
        else { frappe.msgprint(__('Labels recorded. Please allow pop-ups to open the print view.')); }
    }

    print_wo_weighing_labels(work_orders) {
        // FAL #7: once the WO's weighing is complete, print the labels of every weighed
        // container in one print view. Containers already labelled at Accept Weight are
        // skipped server-side (no reprint).
        return Promise.all(work_orders.map((wo) => new Promise((resolve) => {
            frappe.call({
                method: 'medo_compliance.weighing_module.api.print_wo_weighing_labels',
                args: { work_order: wo },
                callback: (r) => resolve(r && r.message),
                error: () => resolve(null),
            });
        }))).then((results) => {
            const win = this._print_win; this._print_win = null;
            const labels = [].concat(...results.map((m) => (m && m.labels) || []));
            const skipped = results.reduce((s, m) => s + ((m && m.skipped) || 0), 0);
            if (!labels.length) {
                if (win) win.close();
                if (skipped) frappe.show_alert({ message: __('All weighed containers were already labelled.'), indicator: 'blue' });
                return;
            }
            frappe.show_alert({ message: __('{0} weighing label(s) recorded for {1} Work Order(s)', [labels.length, work_orders.length]), indicator: 'green' });
            return new Promise((resolve) => frappe.call({
                method: 'medo_compliance.controller.label_tracker.get_label_print_html',
                args: { label_names: labels },
                callback: (r) => { this.open_print_html(r && r.message, win); resolve(); },
                error: () => { if (win) win.close(); resolve(); },
            }));
        });
    }

    check_weighing_complete() {
        // Every material fully dispensed within tolerance (partly-weighed multi-batch lines don't count).
        const all_weighed = this.items.every(item => this.item_done(item));
        if (!all_weighed) return;
        const me = this;
        // Confirm the operation start/stop time, then complete (each WO's weighing Job Card is
        // submitted with this time log so it reads Completed with actual start/end dates).
        // Bypass (Work-Order-anchored) sessions have no Job Card to time-stamp, so completion is
        // just the dispensing-complete confirmation. Legacy sessions also record the operation
        // start/stop time onto the weighing Job Card.
        const bypass = this.job_cards.every((j) => !j.job_card);
        const fields = bypass
            ? [{ fieldtype: 'HTML', options: `<p class="text-muted">${__('All materials are weighed and issued to production for {0} Work Order(s). Confirm to finish dispensing — then declare the produced qty.', [this.job_cards.length])}</p>` }]
            : [
                { fieldtype: 'HTML', options: `<p class="text-muted">${__('All materials are weighed. Confirm the operation start and end time — this completes {0} weighing Job Card(s).', [this.job_cards.length])}</p>` },
                { fieldtype: 'Datetime', fieldname: 'start_time', label: __('Weighing Start'), reqd: 1, default: this.started_at || frappe.datetime.now_datetime() },
                { fieldtype: 'Column Break' },
                { fieldtype: 'Datetime', fieldname: 'end_time', label: __('Weighing End'), reqd: 1, default: frappe.datetime.now_datetime() },
            ];
        const d = new frappe.ui.Dialog({
            title: __('Complete Weighing'),
            fields: fields,
            primary_action_label: __('Complete'),
            primary_action: (v) => {
                if (!bypass) {
                    if (!v.start_time || !v.end_time) { frappe.msgprint(__('Enter both start and end time.')); return; }
                    if (v.end_time < v.start_time) { frappe.msgprint(__('End time must be on or after the start time.')); return; }
                }
                d.hide();
                // Open the label print window NOW, inside the click: browsers block pop-ups
                // opened later from async callbacks. It is filled (or closed) once the WO
                // label set has been recorded.
                me._print_win = window.open('', '_blank');
                me.finalize_complete(v.start_time, v.end_time);
            },
        });
        d.show();
    }

    finalize_complete(start_time, end_time) {
        const me = this;
        // Finalize each selected WO; close once all have finished. Bypass WOs complete
        // Work-Order-anchored (no Job Card); legacy WOs submit their weighing Job Card.
        frappe.dom.freeze(__('Completing…'));
        Promise.all(this.job_cards.map((j) => new Promise((resolve) => {
            frappe.call({
                method: 'medo_compliance.weighing_module.api.complete_weighing',
                args: j.job_card
                    ? { job_card_name: j.job_card, start_time, end_time }
                    : { work_order: j.work_order },
                callback: (r) => resolve(r && r.message),
                error: () => resolve(null),
            });
        }))).then((results) => {
            frappe.dom.unfreeze();
            const total = this.job_cards.length;
            const ok = results.filter((m) => m && m.success).length;
            frappe.show_alert({
                message: __('Weighing completed for {0}/{1} Work Order(s)', [ok, total]),
                indicator: ok === total ? 'green' : 'orange',
            });
            // Print the weighing labels for the Work Orders that completed.
            const completed = this.job_cards.filter((j, i) => results[i] && results[i].success).map((j) => j.work_order);
            if (!completed.length) {
                if (me._print_win) { me._print_win.close(); me._print_win = null; }
                return Promise.resolve();
            }
            return me.print_wo_weighing_labels(completed);
        }).then(() => {
            me.close_shell();
            if (me.frm) { me.frm.reload_doc(); }
            if (me.on_complete) { me.on_complete(); }
        });
    }
}

// Helper function
function wflt(value, precision = 3) {
    return parseFloat((parseFloat(value) || 0).toFixed(precision));
}
