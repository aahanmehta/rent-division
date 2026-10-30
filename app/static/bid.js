// Live running total, progress meter and remaining-to-floor counter on the bid form.
(function () {
  var form = document.getElementById('bid-form');
  if (!form) return;
  var floor = parseFloat(form.dataset.floor);
  var inputs = Array.prototype.slice.call(form.querySelectorAll('input[name="values"]'));
  var totalEl = document.getElementById('total');
  var remEl = document.getElementById('remaining');
  var meter = document.getElementById('meter');
  var submit = document.getElementById('submit');

  function fmt(n) {
    return '$' + n.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  }

  function update() {
    var total = 0, valid = true;
    inputs.forEach(function (el) {
      var v = parseFloat(el.value);
      if (el.value === '' || isNaN(v) || v < 0) { valid = false; return; }
      total += v;
    });
    totalEl.textContent = fmt(total);
    var remaining = floor - total;
    if (remaining > 0.005) {
      remEl.textContent = fmt(remaining) + ' more to reach the minimum';
      remEl.className = 'bad';
    } else {
      remEl.textContent = 'Minimum met';
      remEl.className = 'ok';
    }
    meter.style.width = (floor > 0 ? Math.min(100, total / floor * 100) : 100) + '%';
    meter.parentNode.classList.toggle('met', remaining <= 0.005);
    submit.disabled = !(valid && remaining <= 0.005);
  }

  inputs.forEach(function (el) { el.addEventListener('input', update); });
  update();
})();
