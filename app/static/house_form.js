// Add/remove rows for the room and roommate lists on the create-house form.
document.querySelectorAll('[data-list]').forEach(function (list) {
  var addBtn = document.querySelector('[data-add="' + list.dataset.list + '"]');

  function wire(row) {
    row.querySelector('.remove').addEventListener('click', function () {
      if (list.querySelectorAll('.row').length > 1) {
        row.remove();
      } else {
        row.querySelector('input').value = '';
      }
    });
  }

  list.querySelectorAll('.row').forEach(wire);

  addBtn.addEventListener('click', function () {
    var row = list.querySelector('.row').cloneNode(true);
    row.querySelector('input').value = '';
    list.appendChild(row);
    wire(row);
    row.querySelector('input').focus();
  });
});
