/* The photo on the add and edit forms.

   A person picks a picture and it is shrunk here, so only a small JPEG is
   ever sent. autofill.js offers the shop's photo through window.giftPhoto. That
   one never replaces a photo someone picked or saved. */
(function () {
  var box = document.querySelector("[data-photo]");
  if (!box) return;

  var form = box.closest("form");
  var preview = box.querySelector("[data-photo-preview]");
  var chooser = box.querySelector("[data-photo-file]");
  var choose = box.querySelector("[data-photo-choose]");
  var remove = box.querySelector("[data-photo-remove]");
  var status = box.querySelector("[data-photo-status]");
  var photoData = form.elements.photo_data;
  var removePhoto = form.elements.remove_photo;

  // Matches MAX_SIDE and MAX_BYTES in photos.py, with room to spare.
  var PHOTO_SIDE = 480;
  var PHOTO_LENGTH = 250000;
  // Tracking dots and tiny icons aren't photos.
  var SMALLEST = 50;

  var fromLink = false;
  var refused = false;
  var picks = 0;
  var preparing = false;
  var saveWhenReady = false;

  function say(text) {
    status.textContent = text;
  }

  function has() {
    return !preview.hidden;
  }

  function show(address) {
    if (address) preview.src = address;
    else preview.removeAttribute("src");
    preview.hidden = !address;
    remove.hidden = !address;
    choose.textContent = address ? "Change photo" : "Add photo";
  }

  function set(data, isFromLink) {
    photoData.value = data;
    fromLink = isFromLink;
    show(data);
  }

  // Small JPEG on white. Drawing it again drops whatever else was in the file,
  // such as where a photo was taken.
  function shrink(blob) {
    return new Promise(function (resolve, reject) {
      var address = URL.createObjectURL(blob);
      var image = new Image();
      image.onload = function () {
        URL.revokeObjectURL(address);
        var width = image.naturalWidth;
        var height = image.naturalHeight;
        if (width < SMALLEST || height < SMALLEST) {
          reject(new Error("That picture is too small. Try a bigger one."));
          return;
        }
        var scale = Math.min(1, PHOTO_SIDE / Math.max(width, height));
        var canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(width * scale));
        canvas.height = Math.max(1, Math.round(height * scale));
        var paint = canvas.getContext("2d");
        paint.imageSmoothingQuality = "high";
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
        reject(new Error("Couldn't open that picture. Try a JPEG or PNG."));
      };
      image.src = address;
    });
  }

  function pick(file) {
    picks += 1;
    var mine = picks;
    preparing = true;
    say("Getting your photo ready.");
    shrink(file)
      .then(function (data) {
        if (mine !== picks) return;
        set(data, false);
        say("Photo added. Save to keep it.");
      })
      .catch(function (problem) {
        if (mine !== picks) return;
        saveWhenReady = false;
        say(problem.message);
      })
      .then(function () {
        if (mine !== picks) return;
        preparing = false;
        if (!saveWhenReady) return;
        saveWhenReady = false;
        if (form.requestSubmit) form.requestSubmit();
        else form.submit();
      });
  }

  choose.addEventListener("click", function () {
    chooser.click();
  });
  chooser.addEventListener("change", function () {
    var file = chooser.files[0];
    // Emptied, so the same picture can be picked again after it is removed.
    if (file) pick(file);
    chooser.value = "";
  });
  remove.addEventListener("click", function () {
    picks += 1;
    preparing = false;
    refused = true;
    removePhoto.value = box.getAttribute("data-saved") ? "1" : "";
    set("", false);
    say("Photo removed.");
    choose.focus();
  });
  // Saving in the moment a big photo is still being shrunk would lose it.
  form.addEventListener("submit", function (event) {
    if (!preparing) return;
    event.preventDefault();
    saveWhenReady = true;
  });

  window.giftPhoto = {
    // Whether the shop's photo has a place to go.
    wanted: function () {
      return !has() && !preparing && !refused;
    },
    // A new link: the last shop's photo goes, and a removed one may come back.
    forgetLink: function () {
      if (fromLink) set("", false);
    },
    askAgain: function () {
      refused = false;
    },
    // Resolves to true when the shop's photo was used.
    offer: function (blob, stillAsked) {
      return shrink(blob).then(function (data) {
        if (!stillAsked() || !window.giftPhoto.wanted()) return false;
        set(data, true);
        say("");
        return true;
      });
    },
  };

  // A picture from before a form error, or the one already saved. Nobody knows
  // any more where the first came from, so a link doesn't replace it.
  show(photoData.value || (removePhoto.value === "1" ? "" : box.getAttribute("data-saved")));
  box.hidden = false;
})();
