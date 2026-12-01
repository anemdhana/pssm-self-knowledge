(function () {
  var form = document.getElementById("series");
  if (!form) return;

  var status = document.getElementById("series-status");
  var drop = document.getElementById("series-drop");
  var fileInput = document.getElementById("series-files");
  var list = document.getElementById("series-list");
  var titleInput = document.getElementById("series-title");
  var langInput = document.getElementById("series-lang");
  var runBtn = document.getElementById("series-btn");
  var clearBtn = document.getElementById("series-clear");
  var items = [];

  function setStatus(message, isError) {
    status.textContent = message;
    status.className = "tool-status" + (isError ? " is-error" : "");
  }

  var busy = false;

  function setBusy(next) {
    busy = next;
    clearBtn.disabled = next;
    fileInput.disabled = next;
    renderList();
  }

  function renderList() {
    list.textContent = "";
    items.forEach(function (item, index) {
      var row = document.createElement("li");
      var name = document.createElement("span");
      name.className = "tool-file-name";
      name.textContent = index + 1 + ". " + item.name;
      var up = document.createElement("button");
      up.type = "button";
      up.className = "tool-mini";
      up.textContent = "Up";
      up.disabled = busy || index === 0;
      up.addEventListener("click", function () {
        if (index === 0) return;
        var previous = items[index - 1];
        items[index - 1] = items[index];
        items[index] = previous;
        renderList();
      });
      var down = document.createElement("button");
      down.type = "button";
      down.className = "tool-mini";
      down.textContent = "Down";
      down.disabled = busy || index === items.length - 1;
      down.addEventListener("click", function () {
        if (index === items.length - 1) return;
        var next = items[index + 1];
        items[index + 1] = items[index];
        items[index] = next;
        renderList();
      });
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "tool-mini";
      remove.textContent = "Remove";
      remove.disabled = busy;
      remove.addEventListener("click", function () {
        items.splice(index, 1);
        renderList();
      });
      row.appendChild(name);
      row.appendChild(up);
      row.appendChild(down);
      row.appendChild(remove);
      list.appendChild(row);
    });
    runBtn.disabled = busy || items.length === 0;
  }

  function addFiles(fileList) {
    var pending = Array.prototype.slice.call(fileList || []);
    if (!pending.length) return;
    var chain = Promise.resolve();
    pending.forEach(function (file) {
      chain = chain.then(function () {
        return file.text().then(function (text) {
          items.push({ name: file.name, text: text, note: "", noteLang: "" });
        });
      });
    });
    chain.then(renderList).catch(function () {
      setStatus("Could not read one of the files.", true);
    });
  }

  function downloadText(text, filename, type) {
    var blob = new Blob([text], { type: type });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  var noteApi = form.getAttribute("data-note-api") || "/api/series-note";
  var summaryApi = form.getAttribute("data-summary-api") || "/api/series";
  var fileStem = form.getAttribute("data-file-stem") || "series-card-and-read-more";

  function postNote(item, lang, points) {
    var query = "name=" + encodeURIComponent(item.name) + "&lang=" + encodeURIComponent(lang) + "&points=" + (points ? "1" : "0");
    return fetch(noteApi + "?" + query, {
      method: "POST",
      headers: { "Content-Type": "text/plain; charset=utf-8" },
      body: item.text
    }).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok || !data || !data.ok) {
          throw new Error((data && data.error) || "Could not read " + item.name + ".");
        }
        item.note = data.text;
        item.noteLang = lang;
        item.notePoints = points;
        return item;
      });
    });
  }

  function summarize() {
    if (!items.length) {
      setStatus("Add at least one transcript.", true);
      return;
    }
    if (location.hostname !== "127.0.0.1" && location.hostname !== "localhost") {
      setStatus("Open Tools from the local reader at http://127.0.0.1:8766/#tools", true);
      return;
    }
    var lang = langInput.value || "original";
    var points = items.length === 1;
    setBusy(true);
    var chain = Promise.resolve();
    items.forEach(function (item, index) {
      chain = chain.then(function () {
        if (item.note && item.noteLang === lang && item.notePoints === points) return item;
        setStatus("Reading " + (index + 1) + " of " + items.length + ": " + item.name, false);
        return postNote(item, lang, points);
      });
    });
    chain
      .then(function () {
        setStatus("Writing the card and Read more…", false);
        return fetch(summaryApi, {
          method: "POST",
          headers: { "Content-Type": "application/json; charset=utf-8" },
          body: JSON.stringify({
            title: (titleInput.value || "").trim(),
            lang: lang,
            notes: items.map(function (item) {
              return { name: item.name, text: item.note };
            })
          })
        });
      })
      .then(function (response) {
        return response.json().then(function (data) {
          if (!response.ok || !data || !data.ok) {
            throw new Error((data && data.error) || "Could not write the summary.");
          }
          return data;
        });
      })
      .then(function (data) {
        downloadText(data.html, data.filename || fileStem + ".html", "text/html;charset=utf-8");
        window.setTimeout(function () {
          downloadText(
            data.markdown,
            data.markdown_filename || fileStem + ".md",
            "text/markdown;charset=utf-8"
          );
        }, 450);
        var counts = "Card " + data.card_words + " words. Read more " + data.read_words + " words.";
        setStatus(data.warning ? counts + " " + data.warning : counts + " Downloaded HTML and Markdown.", false);
      })
      .catch(function (error) {
        setStatus(error.message || "Could not write the summary.", true);
      })
      .then(function () {
        setBusy(false);
      });
  }

  drop.addEventListener("dragover", function (event) {
    event.preventDefault();
    drop.classList.add("is-over");
  });
  drop.addEventListener("dragleave", function () {
    drop.classList.remove("is-over");
  });
  drop.addEventListener("drop", function (event) {
    event.preventDefault();
    drop.classList.remove("is-over");
    addFiles(event.dataTransfer && event.dataTransfer.files);
  });
  fileInput.addEventListener("change", function () {
    addFiles(fileInput.files);
    fileInput.value = "";
  });
  clearBtn.addEventListener("click", function () {
    items = [];
    renderList();
    setStatus("", false);
  });
  form.addEventListener("submit", function (event) {
    event.preventDefault();
  });
  runBtn.addEventListener("click", summarize);
  renderList();
})();
