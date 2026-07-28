document.addEventListener('DOMContentLoaded', function () {
  document.body.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-qty-decrease], [data-qty-increase]');
    if (!btn) return;

    var widget = btn.closest('[data-qty-widget]');
    if (!widget) return;

    var qtyEl = widget.querySelector('[data-qty]');
    var qtyInput = widget.querySelector('[data-qty-input]');
    if (!qtyEl) return;

    var qty = parseInt(qtyEl.getAttribute('data-qty'), 10);
    if (btn.hasAttribute('data-qty-increase')) {
      qty += 1;
    } else {
      qty = Math.max(1, qty - 1);
    }
    qtyEl.setAttribute('data-qty', qty);
    qtyEl.textContent = qty;
    if (qtyInput) qtyInput.value = qty;
  });
});
