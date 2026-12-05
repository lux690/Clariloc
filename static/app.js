// 没有这段脚本，表单也能提交。
// 脚本只做两件事：显示字数，以及等待模型时改一下按钮文字。
(function () {
  var box = document.getElementById("document");
  var count = document.getElementById("count");
  var form = document.getElementById("explain-form");

  if (box && count) {
    var refresh = function () {
      count.textContent = String(box.value.length);
    };
    box.addEventListener("input", refresh);
    refresh();
  }

  if (!form) return;

  form.addEventListener("submit", function (event) {
    var clicked = event.submitter;
    if (!clicked || clicked.value !== "explain") return;
    clicked.textContent = "正在整理，请稍等…";
    // 立刻禁用会让有的浏览器丢掉按钮的值，所以等提交开始后再禁用。
    window.setTimeout(function () {
      clicked.disabled = true;
    }, 0);
  });
})();
