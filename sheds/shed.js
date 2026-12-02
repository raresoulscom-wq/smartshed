// Fills in relative dates ("in 12 days", "3 years ago") and today's Local Law 48 rate, so the
// static page never has to change just because time passed.
(function () {
  var DAY = 86400000;
  var today = new Date(); today.setHours(12, 0, 0, 0);
  function parse(d) { return new Date(d + "T12:00:00"); }
  function addYears(d, n) { var x = new Date(d); x.setFullYear(x.getFullYear() + n); if (x.getMonth() !== d.getMonth()) x.setDate(0); return x; }
  function ago(from) {
    var m = (today.getFullYear() - from.getFullYear()) * 12 + today.getMonth() - from.getMonth();
    if (today.getDate() < from.getDate()) m--;
    if (m < 1) return Math.max(0, Math.round((today - from) / DAY)) + " days ago";
    var y = Math.floor(m / 12), r = m % 12;
    return [y ? y + " year" + (y > 1 ? "s" : "") : "", r ? r + " month" + (r > 1 ? "s" : "") : ""].filter(Boolean).join(" ") + " ago";
  }
  function until(d) {
    var n = Math.round((d - today) / DAY);
    if (n === 0) return "today";
    if (n < 0) return "passed";
    if (n < 60) return "in " + n + " day" + (n > 1 ? "s" : "");
    var mo = Math.round(n / 30.4);
    return mo < 24 ? "in about " + mo + " months" : "in about " + Math.round(mo / 12) + " years";
  }
  document.querySelectorAll("time[data-rel]").forEach(function (t) {
    var d = parse(t.getAttribute("datetime")), n = (d - today) / DAY, li = t.closest("li");
    var s = document.createElement("span"); s.className = "rel";
    s.textContent = (li && li === li.parentNode.firstElementChild) || !li ? ago(d) : until(d);
    if (!li) { t.textContent += " (" + ago(d) + ")"; return; }
    t.appendChild(s);
    if (n < 0) li.classList.add("past"); else if (n <= 45) li.classList.add("soon");
  });
  document.querySelectorAll(".money[data-first]").forEach(function (m) {
    var f = parse(m.getAttribute("data-first")), o = m.querySelector("output");
    var d180 = new Date(f.getTime() + 180 * DAY);
    if (today < d180) { o.textContent = "$0"; return; }
    var rate = today >= addYears(f, 4) ? 200 : today >= addYears(f, 3) ? 100 : 10;
    o.textContent = "$" + rate;
    var len = parseFloat(m.getAttribute("data-length"));
    if (len > 0) {
      var p = document.createElement("p"); p.className = "est";
      p.textContent = "About $" + Math.min(rate * len, 6000).toLocaleString("en-US") + " for a month with no work in progress.";
      m.appendChild(p);
    }
  });
})();
