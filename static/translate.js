(function () {
  var form = document.getElementById("translate");
  if (!form) return;

  var status = document.getElementById("translate-status");
  var fileInput = document.getElementById("translate-file");
  var titleInput = document.getElementById("translate-title");
  var langInput = document.getElementById("translate-lang");
  var button = document.getElementById("translate-btn");

  function setStatus(message, isError) {
    status.textContent = message;
    status.className = "tool-status" + (isError ? " is-error" : "");
  }

  function downloadHtml(html, filename) {
    var blob = new Blob([html], { type: "text/html;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = filename || "reading-precise-en.html";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  button.addEventListener("click", function () {
    var file = fileInput.files && fileInput.files[0];
    if (!file) {
      setStatus("Choose an HTML file.", true);
      return;
    }
    if (location.hostname !== "127.0.0.1" && location.hostname !== "localhost") {
      setStatus("Open Tools from the local reader at http://127.0.0.1:8766/#tools", true);
      return;
    }
    button.disabled = true;
    setStatus("Translating…");
    var name = encodeURIComponent(file.name || "reading.html");
    var title = encodeURIComponent(titleInput.value || "");
    var lang = encodeURIComponent(langInput.value || "en");
    fetch("/api/translate?name=" + name + "&title=" + title + "&lang=" + lang, {
      method: "POST",
      headers: { "Content-Type": "text/html; charset=utf-8" },
      body: file,
    })
      .then(function (response) {
        return response.json().then(function (data) {
          if (!response.ok || !data.ok) {
            throw new Error(data.error || "The reading could not be translated.");
          }
          return data;
        });
      })
      .then(function (data) {
        downloadHtml(data.html, data.filename);
        setStatus("Download started.");
      })
      .catch(function (error) {
        setStatus(error.message || "The reading could not be translated.", true);
      })
      .then(function () {
        button.disabled = false;
      });
  });
})();
