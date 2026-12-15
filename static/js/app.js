// ReCircle app pages: small progressive enhancements. Sab kuch bina JS ke bhi chalta hai.
(function () {
    "use strict";

    // Confirmation dialog: <form data-confirm="Are you sure?"> submit se pehle poochta hai.
    // Server side checks phir bhi hote hain; ye sirf galti se click hone se bachata hai.
    document.addEventListener("submit", function (event) {
        var form = event.target;
        var message = form.getAttribute && form.getAttribute("data-confirm");
        if (message && !window.confirm(message)) {
            event.preventDefault();
        }
    });

    // Filters: select badalte hi form submit (Apply button phir bhi hai).
    document.querySelectorAll("[data-autosubmit]").forEach(function (select) {
        select.addEventListener("change", function () {
            select.form.submit();
        });
    });
})();
