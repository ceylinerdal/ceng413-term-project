// Live sprint board (FR-23): simple polling, no libraries.
// Every few seconds ask the server for the current board (an HTML fragment
// rendered by the same template as the page) and show it if it changed.
(function () {
  "use strict";
  var board = document.getElementById("board");
  var note = document.getElementById("live-note");
  if (!board) { return; }

  var url = board.dataset.liveUrl;
  var interval = Number(board.dataset.interval) || 3000;
  var lastHtml = null;
  var busy = false;

  function refresh() {
    // Skip when the tab is in the background or a request is still running.
    if (document.hidden || busy) { return; }
    busy = true;
    fetch(url, { cache: "no-store" })
      .then(function (response) {
        if (!response.ok) { throw new Error("HTTP " + response.status); }
        return response.text();
      })
      .then(function (html) {
        if (html !== lastHtml) {
          // The fragment comes from our own server and Jinja has already
          // escaped all user text in it, so inserting it as HTML is safe.
          board.innerHTML = html;
          lastHtml = html;
        }
        note.textContent = "Live. Last checked " + new Date().toLocaleTimeString() + ".";
      })
      .catch(function () {
        note.textContent = "Connection problem. Trying again...";
      })
      .then(function () { busy = false; });
  }

  setInterval(refresh, interval);
  // Refresh at once when the user comes back to the tab.
  document.addEventListener("visibilitychange", refresh);
})();
