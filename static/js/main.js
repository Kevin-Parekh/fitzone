// FitZone main.js - vanilla JavaScript only.
document.addEventListener("DOMContentLoaded", function () {

    var root = document.documentElement;
    function applyTheme(theme) {
        if (theme !== "light" && theme !== "dark") return;
        root.dataset.theme = theme;
        root.dataset.bsTheme = theme;
        root.style.colorScheme = theme;
        document.getElementById("themeColor").content = theme === "dark" ? "#101010" : "#ffffff";
        document.querySelectorAll("[data-set-theme]").forEach(function (button) {
            button.setAttribute("aria-pressed", String(button.dataset.setTheme === theme));
        });
        try { localStorage.setItem("fitzone-theme", theme); } catch (e) {}
        document.dispatchEvent(new CustomEvent("fitzone:themechange", { detail: { theme: theme } }));
        updateCharts();
    }
    document.querySelectorAll("[data-set-theme]").forEach(function (button) {
        button.addEventListener("click", function () { applyTheme(button.dataset.setTheme); });
    });
    window.addEventListener("storage", function (event) {
        if (event.key === "fitzone-theme" && (event.newValue === "light" || event.newValue === "dark")) applyTheme(event.newValue);
    });
    function updateCharts() {
        if (!window.Chart) return;
        var style = getComputedStyle(root);
        var text = style.getPropertyValue("--fz-muted").trim();
        var grid = style.getPropertyValue("--fz-border").trim();
        Object.values(Chart.instances).forEach(function (chart) {
            if (chart.options.scales) Object.keys(chart.options.scales).forEach(function (axis) {
                chart.options.scales[axis].ticks.color = text;
                chart.options.scales[axis].grid.color = grid;
            });
            chart.options.plugins.legend.labels.color = text;
            chart.update("none");
        });
    }
    applyTheme(root.dataset.theme || "dark");

    // Custom navigation keeps theme controls accessible even when the menu is closed.
    var menu = document.getElementById("fzNav");
    var menuButton = document.querySelector(".fz-menu-toggle");
    function closeMenu() {
        if (!menu || !menuButton) return;
        menu.classList.remove("is-open");
        menuButton.setAttribute("aria-expanded", "false");
        menuButton.setAttribute("aria-label", "Open navigation");
        menuButton.querySelector("i").className = "bi bi-list";
    }
    if (menu && menuButton) {
        menuButton.addEventListener("click", function () {
            var open = menu.classList.toggle("is-open");
            menuButton.setAttribute("aria-expanded", String(open));
            menuButton.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
            menuButton.querySelector("i").className = "bi " + (open ? "bi-x-lg" : "bi-list");
        });
        menu.querySelectorAll("a").forEach(function (link) { link.addEventListener("click", closeMenu); });
        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && menu.classList.contains("is-open")) { closeMenu(); menuButton.focus(); }
        });
        document.addEventListener("click", function (event) {
            if (!event.target.closest(".fz-navbar")) closeMenu();
        });
        var menuViewportWidth = window.innerWidth;
        window.addEventListener("resize", function () {
            if (window.innerWidth !== menuViewportWidth) {
                menuViewportWidth = window.innerWidth;
                closeMenu();
            }
        });
    }

    document.querySelectorAll("input[type=password]").forEach(function (input) {
        var wrapper = document.createElement("div");
        wrapper.className = "fz-password-wrap";
        ["mb-3", "mb-4"].forEach(function (className) {
            if (input.classList.contains(className)) { wrapper.classList.add(className); input.classList.remove(className); }
        });
        input.parentNode.insertBefore(wrapper, input);
        wrapper.appendChild(input);
        var toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "fz-password-toggle";
        toggle.setAttribute("aria-label", "Show password");
        toggle.setAttribute("aria-pressed", "false");
        toggle.innerHTML = '<i class="bi bi-eye" aria-hidden="true"></i>';
        toggle.addEventListener("click", function () {
            var show = input.type === "password";
            input.type = show ? "text" : "password";
            toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
            toggle.setAttribute("aria-pressed", String(show));
            toggle.innerHTML = '<i class="bi ' + (show ? 'bi-eye-slash' : 'bi-eye') + '" aria-hidden="true"></i>';
        });
        wrapper.appendChild(toggle);
    });

    document.querySelectorAll(".table-responsive").forEach(function (region) {
        region.tabIndex = 0;
        region.setAttribute("role", "region");
        var heading = region.closest(".fz-card");
        heading = heading && heading.querySelector("h2, h3");
        region.setAttribute("aria-label", (heading ? heading.textContent.trim() : "Data table") + ". Scroll horizontally for more columns.");
    });
    var backTop = document.querySelector(".fz-back-top");
    if (backTop) {
        window.addEventListener("scroll", function () { backTop.hidden = window.scrollY < 600; }, { passive: true });
        backTop.addEventListener("click", function () { window.scrollTo({ top: 0, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); });
    }

    // Keep errors and warnings visible so the user can act on them.
    document.querySelectorAll(".fz-alert").forEach(function (el) {
        if (el.classList.contains("alert-dismissible") && el.classList.contains("alert-success")) {
            setTimeout(function () {
                if (window.bootstrap && bootstrap.Alert) { bootstrap.Alert.getOrCreateInstance(el).close(); }
                else { el.remove(); }
            }, 4000);
        }
    });

    // Search box above a table: <input data-search-target="#tableId">
    document.querySelectorAll("[data-search-target]").forEach(function (input) {
        var table = document.querySelector(input.dataset.searchTarget);
        if (!table) return;
        input.addEventListener("input", function () {
            var q = input.value.toLowerCase();
            table.querySelectorAll("tbody tr").forEach(function (tr) {
                tr.style.display = tr.textContent.toLowerCase().indexOf(q) === -1 ? "none" : "";
            });
        });
    });

    // BMI calculator
    var btn = document.getElementById("bmiBtn");
    if (btn) {
        btn.addEventListener("click", function () {
            var h = parseFloat(document.getElementById("bmiHeight").value);
            var w = parseFloat(document.getElementById("bmiWeight").value);
            var out = document.getElementById("bmiResult");
            if (!(h > 0) || !(w > 0)) { out.innerHTML = '<span class="fz-error">Enter height in cm and weight in kg.</span>'; return; }
            var bmi = w / Math.pow(h / 100, 2);
            var cat, cls;
            if (bmi < 18.5) { cat = "Underweight"; cls = "text-warning"; }
            else if (bmi < 25) { cat = "Normal weight"; cls = "text-success"; }
            else if (bmi < 30) { cat = "Overweight"; cls = "text-warning"; }
            else { cat = "Obese range"; cls = "text-danger"; }
            out.innerHTML = '<span class="bmi-num">' + bmi.toFixed(1) + '</span> <span class="fw-semibold ' + cls + '">' + cat + '</span>';
        });
        btn.click();
    }
});
