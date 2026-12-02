// SpendWise — vanilla JS (no libraries, works offline)
(function () {
  "use strict";

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var SVG_NS = "http://www.w3.org/2000/svg";

  function inr(n) {
    return "₹" + Number(n || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function inrShort(n) {
    if (n >= 100000) return "₹" + (n / 100000).toFixed(n % 100000 ? 1 : 0) + "L";
    if (n >= 1000) return "₹" + (n / 1000).toFixed(n % 1000 ? 1 : 0) + "k";
    return "₹" + Math.round(n);
  }

  function el(name, attrs, parent) {
    var node = document.createElementNS(SVG_NS, name);
    for (var k in attrs) node.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(node);
    return node;
  }

  // Smooth curve through points: cubic Bézier with horizontal tangents at every point.
  // Control points sit halfway between neighbours, so the curve never overshoots in y.
  function smoothPath(pts) {
    if (!pts.length) return "";
    var d = "M" + pts[0][0] + "," + pts[0][1];
    for (var i = 1; i < pts.length; i++) {
      var p0 = pts[i - 1], p1 = pts[i], mx = (p0[0] + p1[0]) / 2;
      d += " C" + mx + "," + p0[1] + " " + mx + "," + p1[1] + " " + p1[0] + "," + p1[1];
    }
    return d;
  }

  function niceMax(v) {
    if (v <= 0) return 1000;
    var pow = Math.pow(10, Math.floor(Math.log10(v)));
    var steps = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10];
    for (var i = 0; i < steps.length; i++) if (steps[i] * pow >= v) return steps[i] * pow;
    return 10 * pow;
  }

  // ------------------------------------------------------------------
  // Line chart
  // ------------------------------------------------------------------
  function initChart() {
    var box = document.getElementById("trend-chart");
    var dataEl = document.getElementById("chart-data");
    if (!box || !dataEl) return;
    var all = JSON.parse(dataEl.textContent);
    var tip = document.getElementById("chart-tip");
    var titleEl = document.getElementById("chart-title");
    var totalEl = document.getElementById("chart-total");
    var W = 760, H = 250, PL = 52, PR = 18, PT = 22, PB = 34;
    var svg = null;

    function render(range) {
      var s = all[range];
      if (svg) svg.remove();
      tip.classList.remove("show");

      var n = s.labels.length;
      var max = niceMax(Math.max.apply(null, s.expense.concat(s.income)) * 1.1);
      var x = function (i) { return PL + (n === 1 ? (W - PL - PR) / 2 : i * (W - PL - PR) / (n - 1)); };
      var y = function (v) { return PT + (1 - v / max) * (H - PT - PB); };

      svg = el("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": s.title });
      var defs = el("defs", {}, svg);
      var lg = el("linearGradient", { id: "lineGrad", x1: "0", y1: "0", x2: "1", y2: "0" }, defs);
      el("stop", { offset: "0%", "stop-color": "#a855f7" }, lg);
      el("stop", { offset: "100%", "stop-color": "#c026d3" }, lg);
      var ag = el("linearGradient", { id: "areaGrad", x1: "0", y1: "0", x2: "0", y2: "1" }, defs);
      el("stop", { offset: "0%", "stop-color": "#c026d3", "stop-opacity": "0.35" }, ag);
      el("stop", { offset: "100%", "stop-color": "#c026d3", "stop-opacity": "0" }, ag);

      // Grid + y-axis labels
      for (var g = 0; g <= 4; g++) {
        var gv = max * g / 4, gy = y(gv);
        el("line", { x1: PL, x2: W - PR, y1: gy, y2: gy, class: "grid-line" }, svg);
        var t = el("text", { x: PL - 10, y: gy + 4, "text-anchor": "end", class: "axis-label" }, svg);
        t.textContent = inrShort(gv);
      }
      // X-axis labels
      s.labels.forEach(function (lab, i) {
        var t = el("text", { x: x(i), y: H - 10, "text-anchor": "middle", class: "axis-label" }, svg);
        t.textContent = range === "Y" ? lab.split(" ")[0] : lab;
      });

      var expPts = s.expense.map(function (v, i) { return [x(i), y(v)]; });
      var incPts = s.income.map(function (v, i) { return [x(i), y(v)]; });
      var expD = smoothPath(expPts);

      var area = el("path", {
        d: expD + " L" + x(n - 1) + "," + y(0) + " L" + x(0) + "," + y(0) + " Z", class: "area"
      }, svg);
      var incLine = el("path", { d: smoothPath(incPts), class: "line-inc" }, svg);
      var expLine = el("path", { d: expD, class: "line-exp" }, svg);
      var hover = el("line", { x1: 0, x2: 0, y1: PT, y2: H - PB, class: "hover-line" }, svg);
      var dots = expPts.map(function (p) { return el("circle", { cx: p[0], cy: p[1], r: 4.5, class: "pt" }, svg); });
      var hit = el("rect", { x: 0, y: 0, width: W, height: H, fill: "transparent" }, svg);

      box.insertBefore(svg, tip);

      // Header
      titleEl.textContent = s.title;
      var total = s.expense.reduce(function (a, b) { return a + b; }, 0);
      totalEl.textContent = inr(total);

      // Draw-in animation (stroke-dashoffset)
      [expLine, incLine].forEach(function (path, idx) {
        if (reduceMotion) return;
        var len = path.getTotalLength();
        path.style.strokeDasharray = len;
        path.style.strokeDashoffset = len;
        path.getBoundingClientRect();
        path.style.transition = "stroke-dashoffset " + (idx ? 1.1 : 1.3) + "s cubic-bezier(.4,0,.2,1)";
        requestAnimationFrame(function () { path.style.strokeDashoffset = "0"; });
      });
      setTimeout(function () {
        area.classList.add("show");
        dots.forEach(function (d) { d.classList.add("show"); });
        setActive(n - 1);
      }, reduceMotion ? 0 : 900);

      function setActive(i) {
        dots.forEach(function (d, j) { d.classList.toggle("active", j === i); d.setAttribute("r", j === i ? 6.5 : 4.5); });
        hover.setAttribute("x1", x(i));
        hover.setAttribute("x2", x(i));
        hover.classList.add("show");
        tip.innerHTML = "<b>" + inr(s.expense[i]) + "</b><span>" + s.labels[i] + " · income " + inr(s.income[i]) + "</span>";
        tip.style.left = (x(i) / W * 100) + "%";
        var frac = x(i) / W;
        tip.classList.toggle("edge-right", frac > 0.8);
        tip.classList.toggle("edge-left", frac < 0.2);
        tip.style.top = (y(s.expense[i]) / H * 100) + "%";
        tip.classList.add("show");
      }

      function nearest(evt) {
        var r = svg.getBoundingClientRect();
        var vx = (evt.clientX - r.left) / r.width * W;
        var best = 0;
        for (var i = 1; i < n; i++) if (Math.abs(x(i) - vx) < Math.abs(x(best) - vx)) best = i;
        return best;
      }
      hit.addEventListener("mousemove", function (e) { setActive(nearest(e)); });
      hit.addEventListener("touchstart", function (e) { setActive(nearest(e.touches[0])); }, { passive: true });
      hit.addEventListener("mouseleave", function () { setActive(n - 1); });
    }

    document.querySelectorAll(".toggle button[data-range]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        document.querySelectorAll(".toggle button[data-range]").forEach(function (b) { b.classList.remove("active"); });
        btn.classList.add("active");
        render(btn.dataset.range);
      });
    });
    render("M");
  }

  // ------------------------------------------------------------------
  // Donut: animate segments from 0
  // ------------------------------------------------------------------
  function initDonut() {
    document.querySelectorAll(".donut .seg").forEach(function (seg) {
      var len = Math.max(parseFloat(seg.dataset.len) || 0, 0);
      var start = parseFloat(seg.dataset.start) || 0;
      seg.style.strokeDashoffset = "0";
      setTimeout(function () {
        seg.style.strokeDasharray = len + " " + (100 - len);
        seg.style.strokeDashoffset = String(-start);
      }, reduceMotion ? 0 : 250);
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    // Staggered entrance: 60ms between cards
    document.querySelectorAll(".main .card, .main .animate").forEach(function (c, i) {
      c.style.setProperty("--d", Math.min(i * 60, 600) + "ms");
    });

    // Confirm before destructive actions: <form data-confirm="...">
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (e) {
        if (!window.confirm(form.dataset.confirm)) e.preventDefault();
      });
    });

    // Flash messages: close button + auto-dismiss
    document.querySelectorAll(".flash").forEach(function (f, i) {
      var dismiss = function () { f.classList.add("hide"); setTimeout(function () { f.remove(); }, 350); };
      var btn = f.querySelector(".close");
      if (btn) btn.addEventListener("click", dismiss);
      setTimeout(dismiss, 5000 + i * 600);
    });

    // Animate bars from 0 to their target size
    setTimeout(function () {
      document.querySelectorAll("[data-width]").forEach(function (b) { b.style.width = b.dataset.width + "%"; });
    }, reduceMotion ? 0 : 150);

    // Close the user menu when clicking elsewhere
    document.addEventListener("click", function (e) {
      document.querySelectorAll("details.user-menu[open]").forEach(function (d) {
        if (!d.contains(e.target)) d.removeAttribute("open");
      });
    });

    // SQL console: one-click examples + Ctrl+Enter
    var sqlBox = document.getElementById("sql");
    document.querySelectorAll(".example").forEach(function (btn) {
      btn.addEventListener("click", function () { sqlBox.value = btn.dataset.sql; sqlBox.form.submit(); });
    });
    if (sqlBox) {
      sqlBox.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) sqlBox.form.submit();
      });
    }

    initDonut();
    initChart();
  });
})();
