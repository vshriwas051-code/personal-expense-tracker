// Personal Expense Tracker — small vanilla JS helpers (no libraries)
document.addEventListener("DOMContentLoaded", function () {
  // Confirm before destructive actions: <form data-confirm="...">
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  // Flash messages: close button + auto-dismiss
  document.querySelectorAll(".flash").forEach(function (el, i) {
    var dismiss = function () {
      el.classList.add("hide");
      setTimeout(function () { el.remove(); }, 400);
    };
    var btn = el.querySelector(".close");
    if (btn) btn.addEventListener("click", dismiss);
    setTimeout(dismiss, 5000 + i * 600);
  });

  // Animate bars from 0 to their target size after the page paints
  requestAnimationFrame(function () {
    setTimeout(function () {
      document.querySelectorAll("[data-width]").forEach(function (el) {
        el.style.width = el.dataset.width + "%";
      });
      document.querySelectorAll("[data-height]").forEach(function (el) {
        el.style.height = el.dataset.height + "%";
      });
    }, 80);
  });

  // Mobile sidebar toggle
  var toggle = document.querySelector(".menu-toggle");
  var sidebar = document.querySelector(".sidebar");
  if (toggle && sidebar) {
    toggle.addEventListener("click", function () { sidebar.classList.toggle("open"); });
  }

  // SQL console: one-click example queries
  var sqlBox = document.getElementById("sql");
  document.querySelectorAll(".example").forEach(function (btn) {
    btn.addEventListener("click", function () {
      sqlBox.value = btn.dataset.sql;
      sqlBox.form.submit();
    });
  });
  // Ctrl+Enter runs the query
  if (sqlBox) {
    sqlBox.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) sqlBox.form.submit();
    });
  }
});
