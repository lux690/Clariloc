// 没有这段脚本，表单也能提交。
// 脚本只做三件事：显示字数、列出选中的照片、等待模型时改一下按钮文字。
(function () {
  var box = document.getElementById("document");
  var count = document.getElementById("count");
  var hints = document.getElementById("hints");
  var hintCount = document.getElementById("hint-count");
  var form = document.getElementById("explain-form");
  var photos = document.getElementById("photos");
  var photoList = document.getElementById("photo-list");
  var drop = document.getElementById("drop");

  function bindCount(input, output) {
    if (!input || !output) return;
    var refresh = function () {
      output.textContent = String(input.value.length);
    };
    input.addEventListener("input", refresh);
    refresh();
  }

  bindCount(box, count);
  bindCount(hints, hintCount);

  function showFiles() {
    if (!photos || !photoList) return;
    photoList.textContent = "";
    Array.prototype.forEach.call(photos.files, function (file) {
      var item = document.createElement("li");
      item.textContent = file.name;
      photoList.appendChild(item);
    });
    var empty = document.getElementById("photo-empty");
    if (empty) empty.hidden = photos.files.length > 0;
  }

  if (photos) {
    photos.addEventListener("change", showFiles);
  }

  if (drop && photos) {
    drop.addEventListener("dragover", function (event) {
      event.preventDefault();
      drop.classList.add("dragging");
    });
    drop.addEventListener("dragleave", function () {
      drop.classList.remove("dragging");
    });
    drop.addEventListener("drop", function (event) {
      event.preventDefault();
      drop.classList.remove("dragging");
      if (!event.dataTransfer || !event.dataTransfer.files.length) return;
      var carrier = new DataTransfer();
      Array.prototype.forEach.call(event.dataTransfer.files, function (file) {
        carrier.items.add(file);
      });
      photos.files = carrier.files;
      showFiles();
    });
  }

  if (!form) return;

  var busy = {
    explain: "正在整理，请稍等…",
    recognize: "正在识别照片…",
    enrich: "正在按你的信息整理…",
    flowchart: "正在画流程图…"
  };

  form.addEventListener("submit", function (event) {
    var clicked = event.submitter;
    if (!clicked || !busy[clicked.value]) return;
    clicked.textContent = busy[clicked.value];
    // 立刻禁用会让有的浏览器丢掉按钮的值，所以等提交开始后再禁用。
    window.setTimeout(function () {
      clicked.disabled = true;
    }, 0);
  });
})();
