// Switch the results table between the two pricing rules. Both rules are
// already on the page, so switching never touches the server.
(function () {
  var panel = document.getElementById('results-panel');
  var toggle = document.querySelector('.rule-toggle');
  if (!panel || !toggle) return;
  var buttons = Array.prototype.slice.call(toggle.querySelectorAll('button'));

  function show(rule) {
    panel.dataset.show = rule;
    buttons.forEach(function (b) {
      var on = b.dataset.show === rule;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    try { localStorage.setItem('rentRuleView', rule); } catch (e) { /* ignore */ }
  }

  buttons.forEach(function (b) {
    b.addEventListener('click', function () { show(b.dataset.show); });
  });

  var stored = null;
  try { stored = localStorage.getItem('rentRuleView'); } catch (e) { /* ignore */ }
  var valid = buttons.some(function (b) { return b.dataset.show === stored; });
  show(valid ? stored : panel.dataset.default);
})();
