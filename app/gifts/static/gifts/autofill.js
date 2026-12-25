/* Fills in a gift's name, price and photo from its link.

   It only writes into an empty box, or one it filled itself and nobody has
   changed since. The form works the same without it, and can be saved while a
   lookup is still running. */
(function () {
  var field = document.querySelector("[data-autofill]");
  if (!field || !window.fetch) return;

  var form = field.closest("form");
  var link = form.elements.url;
  var button = field.querySelector("[data-autofill-button]");
  var status = field.querySelector("[data-autofill-status]");
  var photo = form.querySelector("[data-photo]");
  var preview = photo.querySelector("[data-photo-preview]");
  var photoData = form.elements.photo_data;
  var removePhoto = form.elements.remove_photo;

  // Matches MAX_SIDE and MAX_BYTES in photos.py, with room to spare.
  var PHOTO_SIDE = 480;
  var PHOTO_LENGTH = 250000;

  var filled = {};
  var photoIsOurs = false;
  var photoRefused = false;
  var asked = link.value.trim();
  var turn = 0;
  var request = null;

  function say(text) {
    status.textContent = text;
  }

  function list(words) {
    if (words.length < 2) return words.join("");
    return words.slice(0, -1).join(", ") + " and " + words[words.length - 1];
  }

  function looksLikeLink(value) {
    return /^(https:\/\/)?[^\s/:]+\.[^\s/.]{2,}(\/\S*)?(\?\S*)?$/i.test(value);
  }

  function isOpen(input) {
    return !input.value.trim() || input.value === filled[input.name];
  }

  // True when something was filled in. An old answer of ours is cleared, so
  // one gift's price never stays on another.
  function fill(name, value) {
    var input = form.elements[name];
    if (!isOpen(input)) return false;
    input.value = value;
    filled[name] = value;
    return Boolean(value);
  }

  function showPhoto(address) {
    if (address) preview.src = address;
    else preview.removeAttribute("src");
    photo.hidden = !address;
  }

  function setPhoto(data) {
    photoData.value = data;
    showPhoto(data);
  }

  function hasPhoto() {
    return !photo.hidden;
  }

  function post(address, key, value) {
    var body = new URLSearchParams();
    body.set(key, value);
    return fetch(address, {
      method: "POST",
      body: body,
      headers: { "X-CSRFToken": form.elements.csrfmiddlewaretoken.value },
      credentials: "same-origin",
      signal: request ? request.signal : undefined,
    }).then(function (response) {
      // Logged out in another tab: the login page comes back instead.
      if (!response.ok || response.redirected) throw new Error("no answer");
      return response;
    });
  }

  // Small JPEG on white. Drawing it again drops whatever else was in the file.
  function shrink(blob) {
    return new Promise(function (resolve, reject) {
      var address = URL.createObjectURL(blob);
      var image = new Image();
      image.onload = function () {
        URL.revokeObjectURL(address);
        var width = image.naturalWidth;
        var height = image.naturalHeight;
        // Tracking dots and tiny icons aren't photos.
        if (width < 50 || height < 50) return reject(new Error("too small"));
        var scale = Math.min(1, PHOTO_SIDE / Math.max(width, height));
        var canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(width * scale));
        canvas.height = Math.max(1, Math.round(height * scale));
        var paint = canvas.getContext("2d");
        paint.fillStyle = "#fff";
        paint.fillRect(0, 0, canvas.width, canvas.height);
        paint.drawImage(image, 0, 0, canvas.width, canvas.height);
        var data = "";
        [0.82, 0.6, 0.4].some(function (quality) {
          data = canvas.toDataURL("image/jpeg", quality);
          return data.length <= PHOTO_LENGTH;
        });
        resolve(data);
      };
      image.onerror = function () {
        URL.revokeObjectURL(address);
        reject(new Error("not a picture"));
      };
      image.src = address;
    });
  }

  var PROBLEMS = {
    refused: "This shop doesn't let apps read its pages. Fill in the details yourself.",
    slow: "The shop took too long to answer. Fill in the details yourself, or try again.",
    unreadable: "Couldn't find a gift on that page. Fill in the details yourself.",
    busy: "That's a lot of links at once. Try again in a minute.",
    link: "",
  };

  function summary(words, found) {
    var text = words.length
      ? "Filled in the " + list(words) + ". Change anything before you save."
      : "Nothing new to fill in. What you had is kept.";
    if (!form.elements.price_text.value.trim()) {
      text += found.other_currency
        ? " The shop's price is in " + found.other_currency + ", so add it in dollars."
        : " No price found.";
    }
    return text;
  }

  function lookUp() {
    var value = link.value.trim();
    if (!looksLikeLink(value)) return;
    asked = value;
    turn += 1;
    var mine = turn;
    if (request) request.abort();
    request = window.AbortController ? new AbortController() : null;
    say("Looking up this gift. You can keep typing, or save now.");
    button.disabled = true;

    post(field.getAttribute("data-look-up"), "url", value)
      .then(function (response) { return response.json(); })
      .then(function (found) {
        if (mine !== turn) return null;
        var words = [];
        if (fill("name", found.name || "")) words.push("name");
        if (fill("price_text", found.price || "")) words.push("price");
        if (photoIsOurs) {
          photoIsOurs = false;
          setPhoto("");
        }
        if (found.problem !== undefined) {
          say(PROBLEMS[found.problem] || "");
          return null;
        }
        if (!found.photo || hasPhoto() || photoRefused) {
          say(summary(words, found));
          return null;
        }
        say((words.length ? "Filled in the " + list(words) + ". " : "") + "Getting the photo.");
        return post(field.getAttribute("data-look-up-photo"), "photo", found.photo)
          .then(function (response) {
            if (response.status !== 200) throw new Error("no photo");
            return response.blob();
          })
          .then(shrink)
          .then(function (data) {
            if (mine !== turn || hasPhoto() || photoRefused) return;
            photoIsOurs = true;
            setPhoto(data);
            words.push("photo");
          })
          .catch(function () {})
          .then(function () {
            if (mine === turn) say(summary(words, found));
          });
      })
      .catch(function () {
        if (mine === turn) say("Couldn't look that up. Fill in the details yourself.");
      })
      .then(function () {
        if (mine === turn) button.disabled = false;
      });
  }

  function showButton() {
    button.hidden = !looksLikeLink(link.value.trim());
  }

  function lookUpNewLink() {
    if (link.value.trim() === asked) return;
    photoRefused = false;
    lookUp();
  }

  // How many letters went in at once, wherever they went in.
  function added(from, to) {
    var start = 0;
    var end = 0;
    while (start < from.length && from[start] === to[start]) start += 1;
    while (end < from.length - start && from[from.length - 1 - end] === to[to.length - 1 - end]) end += 1;
    return to.length - start - end;
  }

  var before = link.value;
  link.addEventListener("input", function () {
    // Several at once is a paste, however the phone's keyboard does it.
    var pasted = added(before, link.value) > 4;
    before = link.value;
    showButton();
    if (pasted) lookUpNewLink();
  });
  link.addEventListener("change", lookUpNewLink);
  button.addEventListener("click", function () {
    photoRefused = false;
    lookUp();
  });
  photo.querySelector("[data-photo-remove]").addEventListener("click", function () {
    photoIsOurs = false;
    photoRefused = true;
    removePhoto.value = photo.getAttribute("data-saved") ? "1" : "";
    setPhoto("");
    say("Photo removed.");
    link.focus();
  });

  // A picture from before a form error, or the one already saved.
  showPhoto(photoData.value || (removePhoto.value === "1" ? "" : photo.getAttribute("data-saved")));
  photoIsOurs = Boolean(photoData.value);
  if (hasPhoto()) say("");
  showButton();
})();
