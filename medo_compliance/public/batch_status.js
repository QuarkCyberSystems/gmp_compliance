// your_app/public/js/batch_status.js
frappe.ui.form.on('Batch', {
  make_dashboard: frm => {
    if (frm.is_new()) return;
    frm.dashboard.clear();
    frappe.call({
      method: 'medo_compliance.api.get_batch_status_balances',
      args: { batch_no: frm.doc.name },
      callback: r => {
        if (!r.message) return;
        const section = frm.dashboard.add_section('', __('Status Balances'));
        r.message.forEach(d => {
          if (d.qty > 0) {
            $(`
              <div class="row mb-2">
                <div class="col-sm-3 small pt-1">${d.warehouse}</div>
                <div class="col-sm-2 small text-right pt-1">${d.qty}</div>
                <div class="col-sm-3 small text-center pt-1">${d.status}</div>
              </div>
            `).appendTo(section);
          }
        });
        frm.dashboard.show();
      }
    });
  }
});
