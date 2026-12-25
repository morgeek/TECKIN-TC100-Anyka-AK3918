  function initPresenceModes(dash) {
    var card = dash.querySelector("#presence_modes");
    if (!card) return;
    var profiles = ["present", "away", "night"];
    var actions = ["privacy", "motion", "recording", "notifications"];
    var modeNames = { present: "Present", away: "Away", night: "Night", custom: "Custom" };
    var translate = window.tc100T || function (s) { return s; };
    var modeSelect = card.querySelector("#presence_mode_choice");
    var currentMode = card.querySelector("#presence_mode_active");
    var feedback = card.querySelector("#presence_feedback");
    var applyButton = card.querySelector("#presence_apply");
    var busy = false;

    function setFeedback(message, kind) {
      if (!feedback) return;
      feedback.textContent = message || "";
      feedback.className = "help mt-2" + (kind ? " has-text-" + kind : "");
    }

    function refresh() {
      return fetch("cgi-bin/action.cgi?cmd=presence_info&format=json&_=" + Date.now(), { cache: "no-store" })
        .then(function (response) { return response.json(); })
        .then(function (result) {
          if (!result || !result.ok || !result.profiles) throw new Error("Presence settings could not be loaded.");
          currentMode.textContent = translate(modeNames[result.mode] || "Custom");
          modeSelect.value = result.mode || "custom";
          profiles.forEach(function (profile) {
            var config = result.profiles[profile] || {};
            var configured = config.configured === 1;
            var status = card.querySelector("#presence_" + profile + "_status");
            if (status) status.textContent = translate(configured ? "Saved profile" : "Choose these actions and save before applying.");
            actions.forEach(function (action) {
              var input = card.querySelector("#presence_" + profile + "_" + action);
              if (input) input.checked = config[action] === 1;
            });
            var option = modeSelect.querySelector('option[value="' + profile + '"]');
            // Home Assistant advertises the same fixed option list. Keep every
            // profile selectable here too; the server rejects an unsaved one.
            if (option) option.disabled = false;
          });
          setFeedback("", "");
        });
    }

    function post(command, values) {
      var body = new URLSearchParams();
      Object.keys(values).forEach(function (key) { body.set(key, values[key]); });
      return csrfFetch("cgi-bin/action.cgi?cmd=" + encodeURIComponent(command) + "&format=json", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: body.toString()
      }).then(function (response) { return response.json(); })
        .then(function (result) {
          if (!result || !result.ok) {
            var message = result && result.error === "profile_not_configured"
              ? "Save this profile before applying it."
              : "The camera refused this presence profile.";
            throw new Error(translate(message));
          }
          return result;
        });
    }

    card.querySelectorAll("[data-presence-save]").forEach(function (button) {
      button.addEventListener("click", function () {
        if (busy) return;
        var profile = button.getAttribute("data-presence-save");
        var values = { profile: profile };
        actions.forEach(function (action) {
          var input = card.querySelector("#presence_" + profile + "_" + action);
          values[action] = input && input.checked ? "1" : "0";
        });
        busy = true;
        button.disabled = true;
        post("presence_profiles_save", values)
          .then(function () {
            return refresh().then(function () { setFeedback(translate("Profile saved. Select Apply profile to use it."), "success"); });
          })
          .catch(function (error) { setFeedback(error.message || translate("Saving the profile failed."), "danger"); })
          .finally(function () { busy = false; button.disabled = false; });
      });
    });

    document.querySelectorAll('#settings_nav [data-tab="tab-system"]').forEach(function (link) {
      link.addEventListener("click", function () { refresh().catch(function () {}); });
    });

    if (applyButton) {
      applyButton.addEventListener("click", function () {
        if (busy) return;
        busy = true;
        applyButton.disabled = true;
        post("presence_apply", { mode: modeSelect.value })
          .then(function () {
            return refresh().then(function () { setFeedback(translate("Presence mode applied."), "success"); });
          })
          .catch(function (error) {
            return refresh().then(function () {
              setFeedback(error.message || translate("Applying the presence mode failed."), "danger");
            });
          })
          .finally(function () { busy = false; applyButton.disabled = false; });
      });
    }

    refresh().catch(function (error) { setFeedback(error.message || translate("Presence settings could not be loaded."), "danger"); });
  }

  // Settings -> System: the weekly time table of the presence profiles (P36-02, scripts/schedules.sh)
  function initSchedules(dash) {
    var card = dash.querySelector("#schedules_card");
    if (!card) return;
    var translate = window.tc100T || function (s) { return s; };
    var rowsBox = card.querySelector("#schedules_rows");
    var enable = card.querySelector("#schedules_enable");
    var active = card.querySelector("#schedules_active");
    var feedback = card.querySelector("#schedules_feedback");
    var addButton = card.querySelector("#schedules_add");
    var saveButton = card.querySelector("#schedules_save");
    var dayNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    var profileNames = { present: "Present", away: "Away", night: "Night" };
    var maxRows = 16;
    var busy = false;

    function setFeedback(message, kind) {
      feedback.textContent = message || "";
      feedback.className = "help mt-2" + (kind ? " has-text-" + kind : "");
    }

    function addRow(entry) {
      if (rowsBox.children.length >= maxRows) { setFeedback(translate("16 rows at most."), "danger"); return; }
      var row = document.createElement("div");
      row.className = "field is-grouped is-grouped-multiline schedule-row";
      var days = document.createElement("div");
      days.className = "control";
      dayNames.forEach(function (name, i) {
        var label = document.createElement("label");
        label.className = "checkbox mr-2 is-size-7";
        var box = document.createElement("input");
        box.type = "checkbox";
        box.setAttribute("data-day", String(i + 1));
        box.checked = !!entry && String(entry.days).indexOf(String(i + 1)) >= 0;
        label.appendChild(box);
        label.appendChild(document.createTextNode(" " + translate(name)));
        days.appendChild(label);
      });
      var time = document.createElement("input");
      time.type = "time";
      time.className = "input is-small schedule-time";
      time.style.width = "8em";
      time.value = entry ? entry.time : "08:00";
      time.setAttribute("aria-label", translate("Time"));
      var profile = document.createElement("select");
      profile.className = "schedule-profile";
      profile.setAttribute("aria-label", translate("Profile"));
      Object.keys(profileNames).forEach(function (key) {
        var option = document.createElement("option");
        option.value = key;
        option.textContent = translate(profileNames[key]);
        profile.appendChild(option);
      });
      profile.value = entry ? entry.profile : "away";
      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "button is-small is-light";
      remove.textContent = translate("Remove");
      remove.addEventListener("click", function () { row.parentNode.removeChild(row); });
      row.appendChild(days);
      var timeControl = document.createElement("div");
      timeControl.className = "control";
      timeControl.appendChild(time);
      row.appendChild(timeControl);
      var profileControl = document.createElement("div");
      profileControl.className = "control select is-small";
      profileControl.appendChild(profile);
      row.appendChild(profileControl);
      var removeControl = document.createElement("div");
      removeControl.className = "control";
      removeControl.appendChild(remove);
      row.appendChild(removeControl);
      rowsBox.appendChild(row);
    }

    function refresh() {
      return fetch("cgi-bin/action.cgi?cmd=schedules_info&format=json&_=" + Date.now(), { cache: "no-store" })
        .then(function (response) { return response.json(); })
        .then(function (result) {
          if (!result || !result.ok) throw new Error(translate("Schedules could not be loaded."));
          enable.checked = result.enabled === 1;
          rowsBox.textContent = "";
          (result.entries || []).forEach(addRow);
          if (result.enabled === 1 && result.active) {
            active.textContent = translate(profileNames[result.active.profile] || "Custom") + " (" + result.active.time + ")";
          } else {
            active.textContent = translate("Nothing (schedules off or empty)");
          }
          if (result.valid === false) setFeedback(translate("The saved schedules file is invalid and is ignored."), "danger");
          else setFeedback("", "");
        });
    }

    addButton.addEventListener("click", function () { addRow(null); });
    saveButton.addEventListener("click", function () {
      if (busy) return;
      var body = new URLSearchParams();
      body.set("sch_enable", enable.checked ? "1" : "0");
      var n = 0;
      var bad = false;
      Array.prototype.forEach.call(rowsBox.children, function (row) {
        var days = "";
        row.querySelectorAll("input[data-day]").forEach(function (box) { if (box.checked) days += box.getAttribute("data-day"); });
        var time = row.querySelector(".schedule-time").value;
        if (!days || !/^[0-2][0-9]:[0-5][0-9]$/.test(time)) { bad = true; return; }
        n += 1;
        body.set("sch_" + n, days + " " + time + " " + row.querySelector(".schedule-profile").value);
      });
      if (bad) { setFeedback(translate("Each row needs at least one day and a time."), "danger"); return; }
      busy = true;
      saveButton.disabled = true;
      csrfFetch("cgi-bin/action.cgi?cmd=schedules_save&format=json", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: body.toString()
      }).then(function (response) { return response.json(); })
        .then(function (result) {
          if (result && result.code === "PROFILE_NOT_SET_UP") throw new Error(translate("A schedule uses a presence profile that is not set up yet: set it up first in the Presence card."));
          if (!result || !result.ok) throw new Error(translate("The camera refused these schedules."));
          return refresh().then(function () { setFeedback(translate("Schedules saved."), "success"); });
        })
        .catch(function (error) { setFeedback(error.message || translate("Saving the schedules failed."), "danger"); })
        .finally(function () { busy = false; saveButton.disabled = false; });
    });

    document.querySelectorAll('#settings_nav [data-tab="tab-system"]').forEach(function (link) {
      link.addEventListener("click", function () { refresh().catch(function () {}); });
    });
    refresh().catch(function (error) { setFeedback(error.message || translate("Schedules could not be loaded."), "danger"); });
  }

  // Settings -> Network: the WireGuard VPN (rc7, scripts/wireguard.sh). The page never receives a private key, except
  // the one of a new phone, shown once in its .conf.
