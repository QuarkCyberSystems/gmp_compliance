// Dispensing Queue
// Operator front door: lists released Work Orders that are staged ("Green") and ready to be
// dispensed, with a split list + detail layout. Selecting a WO shows its material readiness
// against the Staging warehouse; the primary action hands off to the weighing console.
// Backed by medo_compliance.controller.dispensing (get_dispensing_queue / get_wo_dispensing_detail).

frappe.pages['dispensing-queue'].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __('Dispensing Queue'),
		single_column: true,
	});
	wrapper.dq = new DispensingQueue(page);
};

frappe.pages['dispensing-queue'].on_page_show = function (wrapper) {
	if (wrapper.dq) wrapper.dq.refresh();
};

frappe.pages['dispensing-queue'].on_page_hide = function (wrapper) {
	if (wrapper.dq) wrapper.dq.stop_auto_refresh();
};

class DispensingQueue {
	constructor(page) {
		this.page = page;
		this.filter = 'all';
		this.search = '';
		this.selected = null;
		this.rows = [];
		this.timer = null;

		this.page.set_indicator(__('Loading…'), 'gray');
		this.page.add_button(__('Refresh'), () => this.refresh(), { icon: 'refresh' });

		this.render_shell();
		this.bind();
		// First load; then restore a weighing session carried in the URL (?view=weigh&wo=…) —
		// an F5 or crash mid-weighing lands back in the console, state re-derived server-side.
		this.load_queue(false, () => this.maybe_restore_weighing());
		this.start_auto_refresh();
	}

	$(sel) {
		return this.page.main.find(sel);
	}

	render_shell() {
		this.page.main.html(`
			<div class="dq-wrap">
				<div class="dq-toolbar">
					<div class="dq-filters">
						<button class="dq-chip" data-f="ready_dispense">🟢 ${__('Ready to Dispense')}</button>
						<button class="dq-chip" data-f="ready_weigh">🔵 ${__('Ready to Weigh')}</button>
						<button class="dq-chip" data-f="reservable">🟣 ${__('Reservable')}</button>
						<button class="dq-chip" data-f="partial_weighing">🟡 ${__('Req. Weighing')}</button>
						<button class="dq-chip" data-f="partial_staging">🟠 ${__('Req. Staging')}</button>
						<button class="dq-chip" data-f="to_return">♻️ ${__('Return Leftover')}</button>
						<button class="dq-chip active" data-f="all">${__('All')}</button>
					</div>
					<div class="dq-tools">
						<input type="text" class="dq-search form-control"
							placeholder="${__('Scan or search WO / product / batch…')}">
						<button class="dq-staging btn btn-default btn-sm">${__('Staging Stock')}</button>
						<button class="dq-campaign btn btn-default btn-sm">${__('Campaign Weighing')}</button>
						<span class="dq-updated text-muted"></span>
					</div>
				</div>
				<div class="dq-split">
					<div class="dq-list"></div>
					<div class="dq-detail">
						<div class="dq-placeholder">${__('Select a Work Order to see its materials')}</div>
					</div>
				</div>
			</div>
		`);
	}

	bind() {
		const me = this;
		this.$('.dq-chip').on('click', function () {
			me.$('.dq-chip').removeClass('active');
			$(this).addClass('active');
			me.filter = $(this).attr('data-f');
			me.apply_filter();
		});
		this.$('.dq-search').on('input', frappe.utils.debounce(function () {
			me.search = $(this).val() || '';
			me.load_queue();
		}, 250));
		// Enter on a single match (a scan) jumps straight to it.
		this.$('.dq-search').on('keydown', function (e) {
			if (e.key === 'Enter' && me.rows.length === 1) me.select_wo(me.rows[0].name);
		});
		this.$('.dq-list').on('click', '.dq-row', function () {
			me.select_wo($(this).attr('data-wo'));
		});
		this.$('.dq-campaign').on('click', () => me.open_campaign());
		this.$('.dq-staging').on('click', () => me.open_staging_stock());
	}

	open_campaign() {
		const me = this;
		const ready = this.rows.filter((r) => r.badge === 'ready');
		if (!ready.length) {
			frappe.msgprint(__('No ready Work Orders to campaign.'));
			return;
		}
		const d = new frappe.ui.Dialog({
			title: __('Campaign Weighing'),
			fields: [
				{ fieldtype: 'HTML', options: `<p class="text-muted">${__('Select the Work Orders to dispense together. Materials are weighed material-by-material across all selected WOs.')}</p>` },
				{
					fieldtype: 'MultiCheck', fieldname: 'work_orders', label: __('Ready Work Orders'), columns: 1,
					options: ready.map((r) => ({
						label: `${r.name} — ${frappe.utils.escape_html(r.item_name || r.production_item)}`,
						value: r.name, checked: 0,
					})),
				},
			],
			primary_action_label: __('Start Campaign →'),
			primary_action() {
				const wos = d.get_value('work_orders') || [];
				if (!wos.length) {
					frappe.msgprint(__('Select at least one Work Order.'));
					return;
				}
				d.hide();
				me.launch_campaign(wos);
			},
		});
		d.show();
	}

	launch_campaign(work_orders) {
		const me = this;
		frappe.dom.freeze(__('Preparing campaign…'));
		Promise.all(work_orders.map((wo) => new Promise((resolve) => {
			frappe.call({
				method: 'medo_compliance.controller.dispensing.open_weighing',
				args: { work_order: wo },
				callback: (r) => resolve({ job_card: (r.message || {}).job_card || null, work_order: wo }),
				error: () => resolve(null),
			});
		}))).then((jcs) => {
			frappe.dom.unfreeze();
			// A WO is weighable if it resolved at all — bypass WOs have job_card null but are
			// Work-Order-anchored; legacy WOs carry their Job Card.
			const valid = jcs.filter((j) => j && j.work_order);
			if (!valid.length) {
				frappe.msgprint(__('None of the selected Work Orders could be opened for weighing.'));
				return;
			}
			me.open_weighing_panel(valid);
		});
	}

	refresh() {
		this.load_queue();
	}

	start_auto_refresh() {
		this.stop_auto_refresh();
		// Quiet 30s poll so WOs appear as they go Green and drop off when dispensing completes.
		this.timer = setInterval(() => this.load_queue(true), 30000);
	}

	stop_auto_refresh() {
		if (this.timer) {
			clearInterval(this.timer);
			this.timer = null;
		}
	}

	load_queue(silent, on_loaded) {
		const me = this;
		// Fetch ALL (no status filter) so we can show badge counts on the chips and filter instantly.
		frappe.call({
			method: 'medo_compliance.controller.dispensing.get_dispensing_queue',
			args: { status_filter: null, search: this.search || null },
			callback: (r) => {
				me.allRows = r.message || [];
				const c = {};
				me.allRows.forEach((x) => { c[x.status] = (c[x.status] || 0) + 1; });
				me.$('.dq-chip[data-f="ready_dispense"]').html(`🟢 ${__('Ready to Dispense')} (${c.ready_dispense || 0})`).toggleClass('dq-zero', !c.ready_dispense);
				me.$('.dq-chip[data-f="ready_weigh"]').html(`🔵 ${__('Ready to Weigh')} (${c.ready_weigh || 0})`).toggleClass('dq-zero', !c.ready_weigh);
				me.$('.dq-chip[data-f="reservable"]').html(`🟣 ${__('Reservable')} (${c.reservable || 0})`).toggleClass('dq-zero', !c.reservable);
				me.$('.dq-chip[data-f="partial_weighing"]').html(`🟡 ${__('Req. Weighing')} (${c.partial_weighing || 0})`).toggleClass('dq-zero', !c.partial_weighing);
				me.$('.dq-chip[data-f="partial_staging"]').html(`🟠 ${__('Req. Staging')} (${c.partial_staging || 0})`).toggleClass('dq-zero', !c.partial_staging);
				me.$('.dq-chip[data-f="to_return"]').html(`♻️ ${__('Return Leftover')} (${c.to_return || 0})`).toggleClass('dq-zero', !c.to_return);
				me.$('.dq-chip[data-f="all"]').html(`${__('All')} (${me.allRows.length})`);
				me.apply_filter();
				const workable = (c.ready_dispense || 0) + (c.ready_weigh || 0);
				me.page.set_indicator(__('{0} workable', [workable]), workable ? 'green' : 'gray');
				me.$('.dq-updated').text(__('Updated {0}', [(frappe.datetime.now_time() || '').slice(0, 5)]));
				if (me.selected && me.rows.some((x) => x.name === me.selected)) {
					me.$(`.dq-row[data-wo="${me.selected}"]`).addClass('selected');
				}
				if (typeof on_loaded === 'function') on_loaded();
			},
		});
		if (!silent) this.page.set_indicator(__('Loading…'), 'gray');
	}

	apply_filter() {
		const all = this.allRows || [];
		this.rows = this.filter === 'all' ? all : all.filter((x) => x.status === this.filter);
		this.render_list();
	}

	render_list() {
		if (!this.rows.length) {
			const total = (this.allRows || []).length;
			const label = this.filter === 'all' ? __('All') : this.status_meta(this.filter).label;
			const msg = total
				? __('No Work Orders are “{0}”. Pick another status above.', [label])
				: __('No released Work Orders.');
			this.$('.dq-list').html(`<div class="dq-placeholder">${msg}</div>`);
			return;
		}
		const html = this.rows.map((r) => this.row_html(r)).join('');
		this.$('.dq-list').html(html);
	}

	row_html(r) {
		const planned = r.planned_start_date ? frappe.datetime.str_to_user(r.planned_start_date) : '—';
		const overdue = r.planned_start_date && r.planned_start_date < frappe.datetime.now_datetime();
		const sel = r.name === this.selected ? ' selected' : '';
		const st = this.status_meta(r.status);
		return `
			<div class="dq-row badge-${r.badge}${sel}" data-wo="${frappe.utils.escape_html(r.name)}">
				<span class="dq-dot" style="background:${st.color};"></span>
				<div class="dq-row-main">
					<div class="dq-row-top">
						<b>${frappe.utils.escape_html(r.name)}</b>
						<span class="dq-prod">${frappe.utils.escape_html(r.item_name || r.production_item || '')}</span>
					</div>
					<div class="dq-row-sub">
						${this.filter === 'all' ? `<span style="color:${st.color};font-weight:600;">${st.short}</span> · ` : ''}${__('Batch')} <b class="dq-batch">${frappe.utils.escape_html(r.batch || '—')}</b>
						· ${r.staged}/${r.total} ${__('mat.')}
						· <span class="${overdue ? 'dq-overdue' : ''}">${planned}${overdue ? ' ⏰' : ''}</span>
					</div>
				</div>
			</div>`;
	}

	status_meta(status) {
		return ({
			ready_dispense: { label: __('Ready to Dispense'), short: __('Ready'), color: '#28a745' },
			ready_weigh: { label: __('Ready to Weigh'), short: __('To weigh'), color: '#2490ef' },
				reservable: { label: __('Reservable - free stock in staging'), short: __('Reservable'), color: '#6f42c1' },
			partial_weighing: { label: __('Partial - Require items in Weighing'), short: __('Part. weigh'), color: '#e0a800' },
			partial_staging: { label: __('Partial - Require items in Staging'), short: __('Part. stage'), color: '#fd7e14' },
			to_return: { label: __('Return Leftover to Staging'), short: __('Return'), color: '#20c997' },
			weighed: { label: __('Weighed'), short: __('Weighed'), color: '#8d99a6' },
			empty: { label: __('Not staged'), short: __('Waiting'), color: '#c9ced3' },
		})[status] || { label: status || '', short: status || '', color: '#c9ced3' };
	}

	select_wo(name) {
		this.selected = name;
		this.$('.dq-row').removeClass('selected');
		this.$(`.dq-row[data-wo="${name}"]`).addClass('selected');
		this.$('.dq-detail').html(`<div class="dq-placeholder">${__('Loading…')}</div>`);
		frappe.call({
			method: 'medo_compliance.controller.dispensing.get_wo_dispensing_detail',
			args: { work_order: name },
			callback: (r) => this.render_detail(r.message || {}),
		});
	}

	render_detail(d) {
		if (!d.work_order) {
			this.$('.dq-detail').html(`<div class="dq-placeholder">${__('Work Order not found')}</div>`);
			return;
		}
		// read from allRows (unfiltered) so the stepper stays correct even when an action moves the
		// WO out of the active filter (e.g. it leaves "Ready to Weigh" after weighing).
		const row = (this.allRows || this.rows || []).find((x) => x.name === d.work_order) || {};
		const mats = (d.materials || []).map((m) => {
			const tick = m.ok ? '✓' : '✗';
				const uom = frappe.utils.escape_html(m.uom || '');
				const need = m.required_qty || 0;
				const inWeighing = m.reserved_weighing || 0;   // this WO's reserved share in the weighing room
				const inStaging = m.staged_qty || 0;            // physical usable in staging (shared pool)
				const reservedStaging = m.reserved_staging || 0;
				// WO-scoped coverage, not the raw shared-pool total (a 40-against-1 number is just noise).
				let stagingCell;
				const cover = Math.max(0.005, need * 1e-3);   // 2dp staged vs full-precision need (server-consistent)
					if (inWeighing + cover >= need && need > 0) {
					stagingCell = `<span class="text-muted">${__('moved to weighing')}</span>`;
				} else if (inStaging + inWeighing + cover >= need && need > 0) {
					const lock = reservedStaging > 1e-6
						? ` <span class="dq-resv" title="${__('Reserved for this Work Order')}">&#128274;${format_number(reservedStaging, null, 3)}</span>` : '';
					stagingCell = `<span class="dq-avail" title="${__('Available in staging: {0} {1}', [format_number(inStaging, null, 3), uom])}">✓ ${__('Available')}</span>${lock}`;
				} else {
					stagingCell = `<span class="dq-short">⚠ ${__('Short')} ${format_number(Math.max(0, need - inStaging - inWeighing), null, 3)} ${uom}</span>`;
				}
				const weighingCell = inWeighing > 1e-6
					? `${format_number(inWeighing, null, 3)} ${uom}`
					: `<span class="text-muted">—</span>`;
				// Raw-material batch(es) behind this material (FAL feedback #6): reserved in
				// staging / the weighing room or already dispensed; else the WO's planned lot.
				// A reserved/dispensed batch that is not the planned lot is flagged.
				const planned = m.planned_batches || [];
				const WHERE = { staging: __('staging'), weighing: __('weighing'), dispensed: __('dispensed') };
				const batchCell = (m.batches || []).length
					? m.batches.map((b) => {
						const off = planned.length && b.batch_no && !planned.includes(b.batch_no);
						return `<div class="dq-batch${off ? ' dq-batch-off' : ''}"${off ? ` title="${__('Not the planned lot ({0})', [planned.join(', ')])}"` : ''}>`
							+ `<b>${frappe.utils.escape_html(b.batch_no || '—')}</b> `
							+ `<span class="text-muted">${format_number(b.qty, null, 3)} ${WHERE[b.where] || ''}</span></div>`;
					}).join('')
					: (planned.length
						? planned.map((bn) => `<div class="dq-batch"><b>${frappe.utils.escape_html(bn)}</b> <span class="text-muted">${__('planned')}</span></div>`).join('')
						: `<span class="text-muted">—</span>`);
			return `
				<tr class="${m.ok ? 'ok' : 'short'}">
					<td><b>${frappe.utils.escape_html(m.item_code)}</b> <span class="text-muted">${frappe.utils.escape_html(m.item_name || '')}</span>
						${m.narcotic ? '<span class="dq-narc" title="Narcotic — needs second-operator sign-off">☣</span>' : ''}</td>
					<td class="num">${format_number(m.required_qty, null, 3)} ${frappe.utils.escape_html(m.uom || '')}</td>
					<td>${batchCell}</td>
					<td>${stagingCell}</td>
					<td class="num">${weighingCell}</td>
					<td class="num">${m.tolerance ? '±' + format_number(m.tolerance, null, 2) + '%' : '—'}</td>
					<td class="status">${tick}</td>
				</tr>`;
		}).join('');

		// --- Flow stepper: Staged → In Weighing → Weighed → Complete. Maps the WO status to the
		// current step + the ONE next action (panel refreshes in place; no jumping to other WOs). ---
		const status = row.status || 'empty';
		const STEPS = [__('To Dispense'), __('In Weighing'), __('Weighed'), __('Complete')];
		const CUR = { empty: -1, reservable: 0, ready_dispense: 0, partial_staging: 0,
			ready_weigh: 1, partial_weighing: 1, to_return: 2, weighed: 3 };
		const cur = (status in CUR) ? CUR[status] : -1;
		const stepsHtml = STEPS.map((label, i) => {
			const state = i < cur ? 'done' : (i === cur ? 'active' : 'todo');
			const bar = i < STEPS.length - 1 ? `<div class="dq-step-bar ${i < cur ? 'done' : ''}"></div>` : '';
			return `<div class="dq-step ${state}"><div class="dq-step-dot">${state === 'done' ? '✓' : i + 1}</div>`
				+ `<div class="dq-step-label">${label}</div></div>${bar}`;
		}).join('');

		const bigBtn = (cls, label) => `<button class="btn dq-bigbtn ${cls}">${label}</button>`;
		const moveBtn = bigBtn('btn-primary dq-move', __('Move to Weighing →'));
		const weighBtn = (cls) => bigBtn(cls + ' dq-go', __('Start Weighing →'));
		// Material reserved in the room can always be sent back to staging (moved by mistake, or not
		// weighing it now) — this unreserves it so it returns to the shared staging pool.
		const returnBtn = bigBtn('btn-default dq-returnall', __('↩ Return to Staging'));
		let action = '', hint = '';
		if (status === 'ready_dispense') {
			action = moveBtn;
		} else if (status === 'ready_weigh') {
			action = weighBtn('btn-primary') + returnBtn;
		} else if (status === 'partial_weighing') {
			action = moveBtn + weighBtn('btn-default') + returnBtn;
		} else if (status === 'partial_staging') {
			action = moveBtn;
			hint = __('Some materials are not staged yet — only part can be moved.');
		} else if (status === 'to_return') {
			action = bigBtn('btn-primary dq-returnall', __('Return Leftover →'));
		} else if (status === 'weighed') {
			action = bigBtn('btn-primary dq-finish', __('Declare Produced Qty →'));
			hint = __('Dispensing complete — declare the produced qty to create the final Manufacture entry.');
		} else {
			hint = __('Materials are still in the store — not available yet.');
		}

		// Reservable: free staging stock can be reserved to this WO to make it Ready (Phase 2).
			const reserveBtnHtml = bigBtn('btn-primary dq-reserve', __('Reserve available stock →'));
			if (status === 'reservable') {
				action = reserveBtnHtml;
				hint = __('Free stock is available in staging — reserve it to this Work Order to make it ready.');
			} else if (status === 'partial_staging') {
				action = reserveBtnHtml + action;
			}
			const st = this.status_meta(status);
		this.$('.dq-detail').html(`
			<div class="dq-d-head">
				<div class="dq-d-title">${frappe.utils.escape_html(d.work_order)} ·
					${frappe.utils.escape_html(d.item_name || d.production_item)}
					<span style="float:right;color:${st.color};font-weight:600;font-size:13px;">● ${st.label}</span></div>
				<div class="dq-d-meta">
					${__('Batch')} <b>${frappe.utils.escape_html(d.batch || '—')}</b> ·
					${format_number(d.qty, null, 3)} ${frappe.utils.escape_html(d.uom || '')} ·
					${__('BOM')} ${frappe.utils.escape_html(d.bom_no || '—')}
				</div>
			</div>
			<div class="dq-flow">
				<div class="dq-steps">${stepsHtml}</div>
				<div class="dq-flow-action">
					${action}
					${hint ? `<div class="dq-hint">${hint}</div>` : ''}
				</div>
			</div>
			<table class="dq-mat-table">
				<thead><tr>
					<th>${__('Material')}</th><th class="num">${__('Required')}</th><th>${__('Batch')}</th>
					<th>${__('In staging')}</th><th class="num">${__('In weighing')}</th><th class="num">${__('Tol')}</th>
					<th class="status">${__('OK')}</th>
				</tr></thead>
				<tbody>${mats}</tbody>
			</table>
		`);

		this.$('.dq-move').on('click', () => this.open_transfer(d.work_order, 'move'));
		this.$('.dq-returnall').on('click', () => this.open_transfer(d.work_order, 'return'));
		this.$('.dq-go').on('click', () => this.go_to_weighing(d.work_order));
		this.$('.dq-finish').on('click', () => this.declare_produced(d.work_order, d));
			this.$('.dq-reserve').on('click', () => this.reserve_for_wo(d.work_order));
		// Offer "Unreserve staging" whenever this WO is holding an earmarked drum in staging
		// (e.g. after a Return) — releases it back to the shared pool for other Work Orders.
		if ((d.staging_reserved_total || 0) > 1e-6) {
			const lbl = __('Unreserve staging ({0})', [format_number(d.staging_reserved_total, null, 3)]);
			this.$('.dq-flow-action').append(`<button class="btn dq-bigbtn btn-default dq-unreserve">${lbl}</button>`);
			this.$('.dq-unreserve').on('click', () => this.unreserve_staging(d.work_order));
		}
	}

	declare_produced(work_order, d) {
		// Final manufacture step (no Job Cards): declare the actually produced qty; raw-material
		// consumption stays at the full dispensed quantities, shortfall = process loss.
		const dlg = new frappe.ui.Dialog({
			title: __('Declare Produced Qty — {0}', [work_order]),
			fields: [{
				fieldname: 'produced_qty',
				fieldtype: 'Float',
				label: __('Actually produced qty ({0})', [d.uom || '']),
				reqd: 1,
				default: d.qty,
				description: __('Raw materials are consumed at their full dispensed quantities. Any shortfall is recorded as process loss and the Work Order completes.'),
			}],
			primary_action_label: __('Create Manufacture Entry'),
			primary_action: (values) => {
				dlg.hide();
				frappe.call({
					method: 'medo_compliance.controller.dispensing.create_final_manufacture_entry',
					args: { work_order, produced_qty: values.produced_qty },
					freeze: true,
					callback: (r) => {
						if (r.message) frappe.set_route('Form', 'Stock Entry', r.message);
					},
				});
			},
		});
		dlg.show();
	}

	reserve_for_wo(work_order) {
		// Phase 2: reserve free staging stock to this WO to cover its unreserved need (FEFO),
		// turning Reservable -> Ready to Dispense without re-picking.
		const me = this;
		frappe.call({
			method: 'medo_compliance.controller.dispensing.reserve_staging_for_wo',
			args: { work_order },
			freeze: true,
			callback: (r) => {
				const res = r.message || {};
				const n = (res.reserved || []).length;
				const short = Object.keys(res.shortfall || {});
				frappe.show_alert({
					message: n ? __('Reserved {0} batch(es) from staging to {1}', [n, work_order])
						: __('No free staging stock to reserve for this Work Order'),
					indicator: n ? 'green' : 'orange',
				});
				if (short.length) {
					frappe.show_alert({ message: __('Still short on: {0} (pick from store)', [short.join(', ')]), indicator: 'orange' });
				}
				me.load_queue(true, () => { if (me.selected) me.select_wo(me.selected); });
			},
		});
	}

	unreserve_staging(work_order) {
		const me = this;
		frappe.confirm(
			__('Release this Work Order’s reserved staging stock back to the shared pool? Other Work Orders will then be able to use it.'),
			() => {
				frappe.call({
					method: 'medo_compliance.controller.dispensing.unreserve_staging',
					args: { work_order },
					freeze: true,
					callback: (r) => {
						const n = (r.message || {}).released || 0;
						frappe.show_alert({
							message: n ? __('Released {0} reservation(s) back to the staging pool', [n])
								: __('Nothing reserved to release'),
							indicator: n ? 'green' : 'orange',
						});
						me.load_queue(true, () => { if (me.selected) me.select_wo(me.selected); });
					},
				});
			}
		);
	}

	// One modal, two directions: 'move' = Staging → Weighing, 'return' = Weighing → Staging (mirror).
	open_transfer(work_order, mode = 'move') {
		const me = this;
		const isReturn = mode === 'return';
		const dialog = new frappe.ui.Dialog({
			title: isReturn ? __('Return Leftover to Staging — {0}', [work_order])
				: __('Move to Weighing — {0}', [work_order]),
			size: 'large',
			fields: [
				{ fieldtype: 'Data', fieldname: 'scan', label: __('Scan container'),
					description: isReturn
						? __('Or just enter the qty per batch below and Return it to staging.')
						: __('Scan a container label — fills its label qty on the matching row to review & Move.') },
				{ fieldtype: 'Section Break' },
				{ fieldtype: 'HTML', fieldname: 'rows' },
			],
		});
		// Scan → Enter fills the scanned container's label qty on its row (move mode only).
		dialog.fields_dict.scan.$input.on('keydown', (e) => {
			if (e.key !== 'Enter') return;
			e.preventDefault();
			me._fill_from_scan(dialog, dialog.get_value('scan'));
		});
		// Row button: Move (staging→weighing) by default; a return when in return mode or the ↩ button.
		dialog.$wrapper.on('click', '.dq-rowbtn', function () {
			const $row = $(this).closest('[data-item]');
			// Blank means "move the container/available qty" (server decides); anything typed
			// must be a positive plain number -- never silently fall back to the full batch.
			const raw = ($row.find('.dq-rowqty').val() || '').trim();
			let qty = null;
			if (raw !== '') {
				qty = parseFloat(raw);
				if (!isFinite(qty) || qty <= 0) {
					frappe.msgprint(__('Enter a valid quantity greater than zero (or leave blank to move the full container).'));
					return;
				}
			}
			me._do_move(dialog, work_order, {
				item_code: $row.attr('data-item'),
				batch_no: $row.attr('data-batch'),
				qty: qty,
			}, isReturn || $(this).hasClass('dq-return'));
		});
		dialog._mode = mode;
		dialog.show();
		me._render_transfer_rows(dialog, work_order, mode);
	}

	_fill_from_scan(dialog, code) {
		if (!code) return;
		const hit = (dialog._lblMap || {})[code] || (dialog._lblMap || {})[(code || '').trim()];
		dialog.set_value('scan', '');
		if (!hit) {
			frappe.show_alert({ message: __('Container {0} is not staged for this Work Order.', [code]), indicator: 'orange' });
			return;
		}
		const $row = dialog.$wrapper.find(`[data-item="${hit.item}"][data-batch="${hit.batch}"]`);
		// The scan identifies the container; the qty stays the whole staged reservation (FAL #11).
		$row.find('.dq-rowbtn').first().focus();
		if ($row[0]) $row[0].scrollIntoView({ block: 'center' });
		frappe.show_alert({ message: __('Identified {0} · batch {1} — press Move to take the whole container', [hit.item, hit.batch]), indicator: 'blue' });
	}

	_render_transfer_rows(dialog, work_order, mode = 'move') {
		const isReturn = mode === 'return';
		const method = isReturn
			? 'medo_compliance.controller.dispensing.get_weighing_batches'
			: 'medo_compliance.controller.dispensing.get_staging_batches';
		frappe.call({
			method,
			args: { work_order },
			callback: (r) => {
				const items = r.message || [];
				const $w = dialog.fields_dict.rows.$wrapper;
				if (!items.length) {
					$w.html(`<div class="text-muted text-center" style="padding:24px;">${
						isReturn ? __('No leftover reserved in the weighing room to return for this Work Order.')
							: __('No required materials are available in staging for this Work Order.')}</div>`);
					return;
				}
				// scan-fill map applies in move mode only (staging containers carry labels)
				const lblMap = {};
				if (!isReturn) {
					items.forEach((s) => (s.batches || []).forEach((b) => (b.containers || []).forEach((c) => {
						lblMap[c.lbl] = { item: s.item_code, batch: b.batch_no, qty: c.qty };
					})));
				}
				dialog._lblMap = lblMap;
				const warn = isReturn
					? `<div style="background:#e6f7f1;border:1px solid #9fe0cb;border-radius:4px;padding:7px 10px;margin-bottom:10px;font-size:12px;color:#1b7a5a;">
						♻ ${__('Returns the leftover from the weighing room back to staging, freeing it for other Work Orders.')}</div>`
					: `<div style="background:#fff8e1;border:1px solid #ffe082;border-radius:4px;padding:7px 10px;margin-bottom:10px;font-size:12px;color:#8a6d3b;">
						⚠ ${__('Move takes the whole staged container into the weighing room. Weigh the target there, then return the leftover.')}</div>`;
				const badge = {
					ready: `<span style="color:#28a745;font-weight:600;">● ${isReturn ? __('In weighing — to return') : __('In weighing — ready')}</span>`,
					weighing: `<span style="color:#e0a800;font-weight:600;">◐ ${__('Partly in weighing')}</span>`,
					staging: `<span style="color:#8d99a6;font-weight:600;">○ ${__('In staging')}</span>`,
						missing: `<span style="color:#cb2431;font-weight:600;">⚠ ${__('Not reserved — reserve first')}</span>`,
				};
				const srcLabel = isReturn ? __('in weighing') : __('in staging');
				const cards = items.map((s) => {
					const need = (s.to_move != null) ? s.to_move : Math.max(0, s.required_qty - (s.weighing_qty || 0));
					const batches = (s.batches || []).map((b) => {
						// Move takes the WO's whole staged container (FAL #11); the server moves the
						// full reservation, so the qty is shown read-only. Returns stay editable.
						const def = b.qty;
						const btns = isReturn
							? `<button class="btn btn-xs btn-primary dq-rowbtn">${__('Return →')}</button>`
							: `<button class="btn btn-xs btn-primary dq-rowbtn">${__('Move →')}</button>
								<button class="btn btn-xs btn-default dq-rowbtn dq-return" title="${__('Return from weighing to staging')}">↩</button>`;
						return `
							<div data-item="${frappe.utils.escape_html(s.item_code)}" data-batch="${frappe.utils.escape_html(b.batch_no)}"
								 style="border-top:1px solid #ebeef0;padding:7px 0;">
								<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
									<b>${frappe.utils.escape_html(b.batch_no)}</b>
									${b.expiry ? `<span class="text-muted" style="font-size:11px;">${__('exp')} ${b.expiry}</span>` : ''}
									<span class="text-muted" style="font-size:12px;">· ${format_number(b.qty, null, 3)} ${srcLabel}</span>
									<span style="flex:1;"></span>
									<input type="number" step="0.001" min="0" class="form-control input-sm dq-rowqty" style="width:88px;" value="${def != null ? Number(def).toFixed(3) : ''}"${isReturn ? '' : ` readonly title="${__('Whole container is moved')}"`}>
									${btns}
								</div>
							</div>`;
					}).join('');
					return `
						<div style="border:1px solid #d1d8dd;border-radius:6px;padding:10px 12px;margin-bottom:10px;">
							<div style="display:flex;align-items:center;gap:10px;">
								<div style="flex:1;">
									<b style="font-size:14px;">${frappe.utils.escape_html(s.item_code)}</b>
									<span class="text-muted">${frappe.utils.escape_html(s.item_name || '')}</span>
								</div>
								<div>${badge[s.status] || ''}</div>
							</div>
							<div class="text-muted" style="font-size:12px;margin-top:2px;">
								${__('staging')} ${format_number(s.staged_qty || 0, null, 3)} ·
								${__('weighing')} ${format_number(s.weighing_qty || 0, null, 3)} / ${__('need')} ${format_number(s.required_qty, null, 3)}
							</div>
							${batches}
						</div>`;
				}).join('');
				$w.html(warn + cards);
			},
		});
	}

	_do_move(dialog, work_order, args, reverse) {
		const me = this;
		const method = reverse
			? 'medo_compliance.controller.dispensing.return_to_staging'
			: 'medo_compliance.controller.dispensing.move_to_weighing';
		frappe.call({
			method,
			args: Object.assign({ work_order }, args),
			freeze: true,
			callback: (r) => {
				if (!r.message) return;
				frappe.show_alert({
					message: __('{0} {1} of {2} ({3})', [
						reverse ? __('Returned') : __('Moved'),
						format_number(r.message.qty, null, 3), r.message.item_code, r.message.batch_no]),
					indicator: 'green',
				});
				dialog.set_value('scan', '');
				me._render_transfer_rows(dialog, work_order, dialog._mode || 'move');   // refresh modal rows
				me.load_queue(true, () => { if (me.selected) me.select_wo(me.selected); });  // refresh detail too
				dialog.fields_dict.scan.$input.focus();
			},
		});
	}


	open_staging_stock() {
		// Visibility into the Staging warehouse: per item+batch total / reserved / FREE qty, so
		// operators can see what's physically staged and what's unreserved (free to reserve to a WO).
		frappe.call({
			method: 'medo_compliance.controller.dispensing.get_staging_inventory',
			freeze: true,
			callback: (r) => {
				const res = r.message || {};
				const rows = res.rows || [];
				const body = rows.length ? rows.map((x) => `
					<tr>
						<td><b>${frappe.utils.escape_html(x.item_code)}</b> <span class="text-muted">${frappe.utils.escape_html(x.item_name || '')}</span></td>
						<td>${frappe.utils.escape_html(x.batch_no || '—')}${x.expiry ? ` <span class="text-muted" style="font-size:11px;">exp ${x.expiry}</span>` : ''}</td>
						<td class="num">${format_number(x.total_qty, null, 3)}</td>
						<td class="num">${format_number(x.reserved_qty, null, 3)}</td>
						<td class="num"><b style="color:${x.free_qty > 1e-6 ? '#28a745' : '#8d99a6'};">${format_number(x.free_qty, null, 3)}</b></td><td style="white-space:nowrap;">${x.free_qty > 1e-6 ? `<button class="btn btn-xs btn-primary dq-resbtn" data-item="${frappe.utils.escape_html(x.item_code)}" data-batch="${frappe.utils.escape_html(x.batch_no || '')}" data-free="${x.free_qty}">${__('Reserve →')}</button>
							<button class="btn btn-xs btn-default dq-retstore" data-item="${frappe.utils.escape_html(x.item_code)}" data-batch="${frappe.utils.escape_html(x.batch_no || '')}" data-free="${x.free_qty}">${__('Return to Store')}</button>` : ''}</td>
					</tr>`).join('')
					: `<tr><td colspan="6" class="text-muted text-center" style="padding:20px;">${__('Nothing in the staging warehouse.')}</td></tr>`;
				const d = new frappe.ui.Dialog({
					title: __('Staging Stock — {0}', [res.warehouse || '']),
					size: 'large',
					fields: [{ fieldtype: 'HTML', fieldname: 'tbl' }],
				});
				d.fields_dict.tbl.$wrapper.html(`
					<table class="dq-mat-table" style="width:100%;">
						<thead><tr>
							<th>${__('Material')}</th><th>${__('Batch')}</th>
							<th class="num">${__('In staging')}</th><th class="num">${__('Reserved')}</th><th class="num">${__('Free')}</th><th></th>
						</tr></thead>
						<tbody>${body}</tbody>
					</table>
					<p class="text-muted" style="margin-top:10px;font-size:12px;">${__('Free = unreserved stock: reserve it to a Work Order, or return it to a store warehouse.')}</p>`);
				this._stagingDlg = d;
				d.$wrapper.on('click', '.dq-resbtn', (ev) => {
					const $b = $(ev.currentTarget);
					this.open_reserve_dialog($b.attr('data-item'), $b.attr('data-batch'), parseFloat($b.attr('data-free')) || 0);
				});
				d.$wrapper.on('click', '.dq-retstore', (ev) => {
					const $b = $(ev.currentTarget);
					this.open_return_store_dialog($b.attr('data-item'), $b.attr('data-batch'),
						parseFloat($b.attr('data-free')) || 0, res.default_return_warehouse, res.warehouse);
				});
				d.show();
			},
		});
	}

	open_return_store_dialog(item_code, batch_no, free, default_wh, staging_wh) {
		// FAL #12: send free (unreserved) leftover stock from staging back to a store warehouse.
		// The inventory status travels with the batch; reserved stock can't be returned.
		const me = this;
		const d = new frappe.ui.Dialog({
			title: __('Return to Store · {0} · batch {1}', [item_code, batch_no]),
			fields: [
				{ fieldtype: 'Link', fieldname: 'warehouse', label: __('Return to warehouse'), options: 'Warehouse',
					reqd: 1, default: default_wh,
					get_query: () => ({ filters: { is_group: 0, disabled: 0, name: ['!=', staging_wh] } }) },
				{ fieldtype: 'Float', fieldname: 'qty', label: __('Qty to return'), reqd: 1, default: free,
					description: __('Free (unreserved) in staging: {0}', [format_number(free, null, 3)]) },
			],
			primary_action_label: __('Return'),
			primary_action: (v) => {
				frappe.call({
					method: 'medo_compliance.controller.dispensing.return_staging_to_store',
					args: { item_code, batch_no, qty: v.qty, target_warehouse: v.warehouse },
					freeze: true,
					callback: (r) => {
						const m = r.message || {};
						frappe.show_alert({ message: __('Returned {0} to {1} ({2})', [format_number(m.qty, null, 3), v.warehouse, m.stock_entry]), indicator: 'green' });
						d.hide();
						if (me._stagingDlg) me._stagingDlg.hide();
						me.load_queue(true, () => { if (me.selected) me.select_wo(me.selected); });
						me.open_staging_stock();
					},
				});
			},
		});
		d.show();
	}

	open_reserve_dialog(item_code, batch_no, free) {
		// Reserve a specific FREE staging batch to a Released WO that needs the item (Phase 2).
		const me = this;
		frappe.call({
			method: 'medo_compliance.controller.dispensing.wos_needing_item',
			args: { item_code },
			freeze: true,
			callback: (r) => {
				const wos = r.message || [];
				if (!wos.length) {
					frappe.msgprint(__('No released Work Order currently needs {0}.', [item_code]));
					return;
				}
				const opts = wos.map((w) => ({
					label: `${w.work_order} — ${__('needs')} ${format_number(w.shortfall, null, 3)}`,
					value: w.work_order, shortfall: w.shortfall,
				}));
				const d = new frappe.ui.Dialog({
					title: __('Reserve {0} · batch {1}', [item_code, batch_no]),
					fields: [
						{ fieldtype: 'Select', fieldname: 'wo', label: __('Reserve to Work Order'), reqd: 1,
							options: opts.map((o) => o.label).join('\n') },
						{ fieldtype: 'Float', fieldname: 'qty', label: __('Qty to reserve'), reqd: 1,
							default: Math.min(free, opts[0].shortfall),
							description: __('Free in this batch: {0}', [format_number(free, null, 3)]) },
					],
					primary_action_label: __('Reserve'),
					primary_action: (v) => {
						const opt = opts.find((o) => o.label === v.wo) || opts[0];
						frappe.call({
							method: 'medo_compliance.controller.dispensing.reserve_staging_batch',
							args: { work_order: opt.value, item_code, batch_no, qty: v.qty },
							freeze: true,
							callback: (rr) => {
								const ok = (rr.message || {}).reserved;
								frappe.show_alert({
									message: ok ? __('Reserved to {0}', [opt.value]) : __('Could not reserve (no free qty)'),
									indicator: ok ? 'green' : 'orange',
								});
								d.hide();
								me.load_queue(true, () => { if (me.selected) me.select_wo(me.selected); });
								if (me._stagingDlg) me._stagingDlg.hide();
								me.open_staging_stock();   // reopen the panel with fresh free quantities
							},
						});
					},
				});
				d.show();
			},
		});
	}

	go_to_weighing(name) {
		const me = this;
		frappe.call({
			method: 'medo_compliance.controller.dispensing.open_weighing',
			args: { work_order: name },
			freeze: true,
			callback: (r) => {
				const res = r.message || {};
				// One console for both anchors: bypass WOs carry job_card null (WO-anchored),
				// legacy WOs their weighing Job Card. Renders IN-PANEL (no popup).
				me.open_weighing_panel([{ job_card: res.job_card || null, work_order: name }]);
			},
		});
	}

	// ---- In-panel weighing console (no popup): renders into the right detail panel, with the
	// session in the URL (?view=weigh&wo=...) so a refresh or crash restores it — the console
	// re-derives its state from the server (accepted passes are posted Stock Entries). ----

	open_weighing_panel(job_cards) {
		if (typeof WeighingModal === 'undefined') {
			frappe.msgprint(__('Weighing station is loading — please hard-refresh (Ctrl+Shift+R) and retry.'));
			return;
		}
		// Replace any prior session cleanly (scale socket + unload guard).
		if (this._weighing) {
			this._weighing.disconnect_scale && this._weighing.disconnect_scale();
			this._weighing._remove_unload_guard && this._weighing._remove_unload_guard();
			this._weighing = null;
		}
		this.stop_auto_refresh();   // don't redraw the page under the operator
		const $detail = this.$('.dq-detail');
		$detail.html('<div class="dq-weigh-host"></div>');
		this._set_weigh_url(job_cards);
		this._weighing = new WeighingModal({
			job_cards: job_cards,
			container: $detail.find('.dq-weigh-host'),
			on_exit: () => this.close_weighing_panel(),
			on_complete: () => this.load_queue(true, () => { if (this.selected) this.select_wo(this.selected); }),
		});
	}

	close_weighing_panel() {
		this._weighing = null;
		this._set_weigh_url(null);
		this.start_auto_refresh();
		this.load_queue(true, () => {
			if (this.selected) this.select_wo(this.selected);
			else this.$('.dq-detail').html(`<div class="dq-placeholder">${__('Select a Work Order to see its materials')}</div>`);
		});
	}

	_set_weigh_url(job_cards) {
		// Keep the weighing session in the URL so F5 restores it; clear it on exit.
		const url = new URL(window.location.href);
		if (job_cards && job_cards.length) {
			url.searchParams.set('view', 'weigh');
			url.searchParams.set('wo', job_cards.map((j) => j.work_order).filter(Boolean).join(','));
		} else {
			url.searchParams.delete('view');
			url.searchParams.delete('wo');
		}
		window.history.replaceState(null, '', url.toString());
	}

	maybe_restore_weighing() {
		// Deep link / refresh restore: ?view=weigh&wo=WO-A[,WO-B...] re-opens the console.
		if (this._weigh_restored) return;
		this._weigh_restored = true;
		const params = new URLSearchParams(window.location.search);
		if (params.get('view') !== 'weigh') return;
		const wos = (params.get('wo') || '').split(',').filter(Boolean);
		if (!wos.length) return;
		if (wos.length === 1) {
			this.selected = wos[0];
			this.go_to_weighing(wos[0]);
		} else {
			this.launch_campaign(wos);
		}
	}
}
