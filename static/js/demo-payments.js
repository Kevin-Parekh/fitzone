// Presentation only. Demo outcomes are validated by the Flask route.
document.addEventListener("DOMContentLoaded", function () {
    var form = document.getElementById("demoCheckoutForm");
    if (!form) return;
    var previews = {
        upi: ["bi-phone", "UPI payment preview", "Try a UPI-style checkout. No UPI ID, app approval or PIN is required in demo mode."],
        card: ["bi-credit-card", "Card payment preview", "Try a card-style checkout. No card number, expiry date, CVV or OTP is required in demo mode."],
        netbanking: ["bi-bank", "Netbanking preview", "Try a netbanking-style checkout. No bank login, account number or password is required in demo mode."]
    };
    form.querySelectorAll("[name=payment_method]").forEach(function (radio) {
        radio.addEventListener("change", function () {
            var preview = previews[radio.value];
            if (!preview) return;
            document.getElementById("paymentPreviewIcon").className = "bi " + preview[0];
            document.getElementById("paymentPreviewTitle").textContent = preview[1];
            document.getElementById("paymentPreviewText").textContent = preview[2];
        });
    });
    form.addEventListener("submit", function () {
        // Keep the clicked submitter enabled so its action reaches the server.
        form.setAttribute("aria-busy", "true");
        form.classList.add("fz-checkout-submitting");
    });
    window.addEventListener("pageshow", function () {
        form.removeAttribute("aria-busy");
        form.classList.remove("fz-checkout-submitting");
    });
});
