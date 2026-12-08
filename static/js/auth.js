/* ReCircle auth pages: password visibility toggle + confirm-password check. */
(function () {
    'use strict';

    // Password show / hide
    document.addEventListener('click', function (event) {
        var toggle = event.target.closest('[data-rc-password-toggle]');
        if (!toggle) { return; }

        var input = document.getElementById(toggle.getAttribute('aria-controls'));
        if (!input) { return; }

        var show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        toggle.setAttribute('aria-pressed', String(show));
    });

    // Confirm password must match the original
    document.querySelectorAll('[data-rc-match]').forEach(function (confirm) {
        var original = document.getElementById(confirm.getAttribute('data-rc-match'));
        if (!original) { return; }

        function check() {
            var mismatch = confirm.value !== '' && confirm.value !== original.value;
            confirm.setCustomValidity(mismatch ? 'Passwords do not match.' : '');
        }

        confirm.addEventListener('input', check);
        original.addEventListener('input', check);
    });
})();
