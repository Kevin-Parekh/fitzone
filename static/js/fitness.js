document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('[data-add-row]').forEach(function (button) {
        button.addEventListener('click', function () {
            var rows = document.querySelector(button.dataset.addRow);
            if (!rows || rows.children.length >= 40) return;
            var row = rows.querySelector('[data-repeat-row]').cloneNode(true);
            row.querySelectorAll('input, select').forEach(function (input) { input.value = ''; });
            rows.appendChild(row);
        });
    });
    document.addEventListener('click', function (event) {
        var button = event.target.closest('[data-remove-row]');
        if (!button) return;
        var row = button.closest('[data-repeat-row]');
        if (row && row.parentElement.children.length > 1) row.remove();
    });
});
