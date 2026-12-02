(function () {
  var form = document.getElementById("grab-form");
  var input = document.getElementById("post-url");
  var status = document.getElementById("status");
  var results = document.getElementById("results");
  var submit = form.querySelector("button[type='submit']");

  function setStatus(message) {
    status.textContent = message;
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("#copy-caption");
    if (!button) {
      return;
    }
    var caption = document.getElementById("caption");
    var text = caption ? caption.textContent : "";
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        function () {
          setStatus("Caption copied.");
        },
        function () {
          selectCaption(caption);
        }
      );
      return;
    }
    selectCaption(caption);
  });

  function selectCaption(caption) {
    if (caption) {
      var range = document.createRange();
      range.selectNodeContents(caption);
      var selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    setStatus("Caption selected. Copy it with your device's copy command.");
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var link = input.value.trim();
    results.replaceChildren();
    results.setAttribute("aria-busy", "true");
    if (!link) {
      input.setAttribute("aria-invalid", "true");
      input.setAttribute("aria-describedby", "url-help status");
      setStatus("Paste an Instagram link first.");
      results.setAttribute("aria-busy", "false");
      input.focus();
      return;
    }
    input.setAttribute("aria-invalid", "false");
    setStatus("Getting media from Instagram. This can take a few seconds.");
    submit.disabled = true;

    var body = new FormData();
    body.set("url", link);
    fetch("/", {
      method: "POST",
      body: body,
      headers: { Accept: "application/json" }
    })
      .then(function (response) {
        return response.json().then(function (data) {
          return { ok: response.ok, data: data };
        });
      })
      .then(function (result) {
        if (!result.data || !result.data.ok) {
          var problem =
            (result.data && result.data.error) ||
            "Instagram did not return this post. It may be private, or Instagram may have blocked the request. Ask the owner for the file.";
          input.setAttribute("aria-invalid", "true");
          input.setAttribute("aria-describedby", "url-help status");
          setStatus(problem);
          return;
        }
        input.setAttribute("aria-invalid", "false");
        input.setAttribute("aria-describedby", "url-help");
        results.innerHTML = result.data.results_html;
        setStatus(result.data.summary);
      })
      .catch(function () {
        input.setAttribute("aria-invalid", "true");
        setStatus("The request did not finish. Check your connection and try again.");
      })
      .then(function () {
        submit.disabled = false;
        results.setAttribute("aria-busy", "false");
      });
  });
})();
