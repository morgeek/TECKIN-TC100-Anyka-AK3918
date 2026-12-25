  function initWireguard(dash) {
    var card = dash.querySelector("#wireguard_card");
    if (!card) return;
    var translate = window.tc100T || function (s) { return s; };
    var el = function (id) { return card.querySelector("#" + id); };
    var feedback = el("wg_feedback");
    var peersBox = el("wg_peers");
    var phoneConf = el("wg_phone_conf");
    var phoneQr = el("wg_phone_qr");
    var phoneActions = el("wg_phone_actions");
    var lastPhoneName = "phone";
    var busy = false;

    function setFeedback(message, kind) {
      feedback.textContent = message || "";
      feedback.className = "help mt-2" + (kind ? " has-text-" + kind : "");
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
          if (!result || !result.ok) throw new Error((result && (result.error || result.message)) || translate("The camera refused the VPN settings."));
          return result;
        });
    }

    function ago(seconds) {
      if (seconds < 0) return translate("never");
      if (seconds < 120) return seconds + " s";
      if (seconds < 7200) return Math.round(seconds / 60) + " min";
      return Math.round(seconds / 3600) + " h";
    }

    function showPeers(peers) {
      peersBox.textContent = "";
      peers.forEach(function (peer) {
        if (peer.n === 1 || !peer.public_key) return;
        var row = document.createElement("div");
        row.className = "level is-mobile mb-1";
        var left = document.createElement("div");
        left.className = "level-left is-size-7";
        left.textContent = (peer.name || ("#" + peer.n)) + " - " + peer.allowed + " - " + translate("last handshake") + " " + ago(peer.handshake_ago);
        var right = document.createElement("div");
        right.className = "level-right";
        var remove = document.createElement("button");
        remove.type = "button";
        remove.className = "button is-small is-light";
        remove.textContent = translate("Remove");
        remove.addEventListener("click", function () {
          if (busy) return;
          busy = true;
          post("wireguard_del_peer", { wg_peer: String(peer.n) })
            .then(function () { return refresh().then(function () { setFeedback(translate("Phone removed."), "success"); }); })
            .catch(function (error) { setFeedback(error.message, "danger"); })
            .finally(function () { busy = false; });
        });
        right.appendChild(remove);
        row.appendChild(left);
        row.appendChild(right);
        peersBox.appendChild(row);
      });
    }

    function refresh() {
      return fetch("cgi-bin/action.cgi?cmd=wireguard_info&format=json&_=" + Date.now(), { cache: "no-store" })
        .then(function (response) { return response.json(); })
        .then(function (result) {
          if (!result || !result.ok) throw new Error(translate("The VPN settings could not be loaded."));
          el("wg_kernel").hidden = result.kernel !== false;
          el("wg_enable").checked = result.enabled === true;
          var server = (result.peers || []).filter(function (peer) { return peer.n === 1; })[0] || {};
          var state = result.state === "up" ? translate("Tunnel up") : translate("Tunnel down");
          if (result.state === "up" && server.public_key) state += " - " + translate("last handshake") + " " + ago(server.handshake_ago);
          el("wg_state").textContent = result.enabled ? state : translate("Off");
          el("wg_pubkey").value = result.public_key || "";
          el("wg_address").value = result.address || "";
          el("wg_port").value = result.port || "";
          el("wg_mtu").value = result.mtu || "";
          el("wg_peer_name").value = server.name || "";
          el("wg_peer_pubkey").value = server.public_key || "";
          el("wg_peer_allowed").value = server.allowed || "";
          el("wg_peer_endpoint").value = server.endpoint || "";
          el("wg_peer_keepalive").value = server.keepalive || "0";
          el("wg_peer_psk").value = "";
          el("wg_peer_psk").placeholder = server.psk ? translate("unchanged") : "";
          showPeers(result.peers || []);
        });
    }

    el("wg_save").addEventListener("click", function () {
      if (busy) return;
      busy = true;
      el("wg_save").disabled = true;
      post("wireguard_save", {
        wg_enable: el("wg_enable").checked ? "1" : "0",
        wg_address: el("wg_address").value.trim(),
        wg_port: el("wg_port").value.trim(),
        wg_mtu: el("wg_mtu").value.trim(),
        wg_peer_name: el("wg_peer_name").value.trim(),
        wg_peer_pubkey: el("wg_peer_pubkey").value.trim(),
        wg_peer_psk: el("wg_peer_psk").value.trim(),
        wg_peer_allowed: el("wg_peer_allowed").value.trim(),
        wg_peer_endpoint: el("wg_peer_endpoint").value.trim(),
        wg_peer_keepalive: el("wg_peer_keepalive").value.trim()
      }).then(function () { return refresh().then(function () { setFeedback(translate("VPN settings saved."), "success"); }); })
        .catch(function (error) { setFeedback(error.message, "danger"); })
        .finally(function () { busy = false; el("wg_save").disabled = false; });
    });

    el("wg_newkey").addEventListener("click", function () {
      if (busy || !window.confirm(translate("Make a new key for the camera? Every peer has to learn the new public key."))) return;
      busy = true;
      post("wireguard_newkey", {})
        .then(function () { return refresh().then(function () { setFeedback(translate("New key made."), "success"); }); })
        .catch(function (error) { setFeedback(error.message, "danger"); })
        .finally(function () { busy = false; });
    });

    el("wg_add_phone").addEventListener("click", function () {
      if (busy) return;
      busy = true;
      lastPhoneName = (el("wg_phone_name").value.trim() || "phone").replace(/[^A-Za-z0-9._-]/g, "_");
      post("wireguard_add_phone", { wg_name: el("wg_phone_name").value.trim() || "phone" })
        .then(function (result) {
          var conf = result.conf || "";
          phoneConf.textContent = conf;
          phoneConf.hidden = !conf;
          if (phoneActions) phoneActions.hidden = !conf;
          if (phoneQr) {
            phoneQr.textContent = "";
            var svg = conf && typeof tc100QrSvgElement === "function" ? tc100QrSvgElement(conf, 220) : null;
            if (svg) {
              phoneQr.appendChild(svg);
              phoneQr.hidden = false;
            } else {
              phoneQr.hidden = true;
            }
          }
          return refresh().then(function () { setFeedback(translate("Phone added: import these settings in the WireGuard app now, they are shown only once."), "success"); });
        })
        .catch(function (error) { setFeedback(error.message, "danger"); })
        .finally(function () { busy = false; });
    });

    if (el("wg_phone_copy")) {
      el("wg_phone_copy").addEventListener("click", function () {
        var text = phoneConf.textContent || "";
        if (!text) return;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(function () { setFeedback(translate("Copied."), "success"); }).catch(function () {});
        } else {
          var ta = document.createElement("textarea");
          ta.value = text;
          document.body.appendChild(ta);
          ta.select();
          try { document.execCommand("copy"); setFeedback(translate("Copied."), "success"); } catch (e) {}
          document.body.removeChild(ta);
        }
      });
    }

    if (el("wg_phone_dl")) {
      el("wg_phone_dl").addEventListener("click", function () {
        var text = phoneConf.textContent || "";
        if (!text) return;
        var blob = new Blob([text], { type: "text/plain" });
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = (lastPhoneName || "phone") + ".conf";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      });
    }

    document.querySelectorAll('#settings_nav [data-tab="tab-network"]').forEach(function (link) {
      link.addEventListener("click", function () {
        phoneConf.hidden = true;
        phoneConf.textContent = "";
        if (phoneActions) phoneActions.hidden = true;
        if (phoneQr) { phoneQr.hidden = true; phoneQr.textContent = ""; }
        refresh().catch(function () {});
      });
    });
    refresh().catch(function (error) { setFeedback(error.message, "danger"); });
  }

  // Settings -> System: the fleet of TC100 cameras (P36-05, scripts/action.d/fleet.sh). The password typed for the other
  // cameras is sent with the one request and the field is emptied after it.
  function initFleet(dash) {
    var card = dash.querySelector("#fleet_card");
    if (!card) return;
    var translate = window.tc100T || function (s) { return s; };
    var el = function (id) { return card.querySelector("#" + id); };
    var rows = el("fleet_rows");
    var busy = false;

    function setFeedback(message, kind) {
      el("fleet_feedback").textContent = message || "";
      el("fleet_feedback").className = "help mt-2" + (kind ? " has-text-" + kind : "");
    }

    function uptime(s) {
      var n = parseInt(s, 10);
      if (!(n >= 0)) return "-";
      if (n < 3600) return Math.floor(n / 60) + " min";
      if (n < 172800) return Math.floor(n / 3600) + " h";
      return Math.floor(n / 86400) + " d";
    }

    function ramMb(kb) {
      var n = parseInt(kb, 10);
      if (!(n > 0)) return "-";
      return (n / 1024).toFixed(1) + " MB";
    }

    function cell(row, text) {
      var td = document.createElement("td");
      td.textContent = text;
      row.appendChild(td);
      return td;
    }

    function show(result) {
      rows.textContent = "";
      (result.cameras || []).forEach(function (cam) {
        var tr = document.createElement("tr");
        var box = document.createElement("input");
        box.type = "checkbox";
        box.checked = el("fleet_all").checked;
        box.setAttribute("data-ip", cam.ip);
        box.setAttribute("aria-label", cam.host || cam.ip);
        var first = document.createElement("td");
        first.appendChild(box);
        tr.appendChild(first);
        var link = document.createElement("a");
        link.href = "http://" + cam.ip + "/";
        link.target = "_blank";
        link.rel = "noopener";
        link.textContent = (cam.host || cam.ip) + (cam.ip === result.self ? " " + translate("(this camera)") : "");
        var nameCell = document.createElement("td");
        nameCell.appendChild(link);
        tr.appendChild(nameCell);
        cell(tr, cam.ip);
        cell(tr, cam.fw || "-");
        cell(tr, cam.load || "-");
        cell(tr, uptime(cam.up));
        cell(tr, ramMb(cam.mem));
        cell(tr, cam.drop !== undefined && cam.drop !== "" ? cam.drop : "-");
        cell(tr, cam.rssi ? cam.rssi + " dBm" : "-");
        cell(tr, "").setAttribute("data-result", cam.ip);
        rows.appendChild(tr);
      });
      if (!(result.cameras || []).length) setFeedback(translate("No TC100 camera answered (mDNS service records off, or another network)."), "warning");
    }

    function refresh() {
      return fetch("cgi-bin/action.cgi?cmd=fleet_info&format=json&_=" + Date.now(), { cache: "no-store" })
        .then(function (response) { return response.json(); })
        .then(function (result) {
          if (!result || !result.ok) throw new Error((result && result.error) || translate("The fleet could not be loaded."));
          el("fleet_enable").checked = result.enabled === true;
          el("fleet_body").hidden = result.enabled !== true;
          if (result.enabled) show(result);
        });
    }

    function post(command, values) {
      var body = new URLSearchParams();
      Object.keys(values).forEach(function (key) { body.set(key, values[key]); });
      return csrfFetch("cgi-bin/action.cgi?cmd=" + command + "&format=json", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: body.toString()
      }).then(function (response) { return response.json(); })
        .then(function (result) {
          if (!result || !result.ok) throw new Error((result && result.error) || translate("The camera refused the request."));
          return result;
        });
    }

    el("fleet_enable").addEventListener("change", function () {
      post("fleet_save", { fleet_enable: el("fleet_enable").checked ? "1" : "0" })
        .then(function () { setFeedback("", ""); return refresh(); })
        .catch(function (error) { setFeedback(error.message, "danger"); });
    });
    el("fleet_refresh").addEventListener("click", function () {
      setFeedback(translate("Searching…"), "");
      refresh().then(function () { if (rows.children.length) setFeedback("", ""); })
        .catch(function (error) { setFeedback(error.message, "danger"); });
    });
    el("fleet_all").addEventListener("change", function () {
      rows.querySelectorAll("input[data-ip]").forEach(function (box) { box.checked = el("fleet_all").checked; });
    });
    el("fleet_apply").addEventListener("click", function () {
      if (busy) return;
      var ips = [];
      rows.querySelectorAll("input[data-ip]").forEach(function (box) { if (box.checked) ips.push(box.getAttribute("data-ip")); });
      if (!ips.length) { setFeedback(translate("Select at least one camera."), "danger"); return; }
      busy = true;
      el("fleet_apply").disabled = true;
      setFeedback(translate("Working…"), "");
      var password = el("fleet_password").value;
      el("fleet_password").value = "";
      post("fleet_apply", { fleet_do: el("fleet_do").value, fleet_ips: ips.join(" "), fleet_password: password })
        .then(function (result) {
          var done = 0;
          (result.results || []).forEach(function (r) {
            var td = rows.querySelector('[data-result="' + r.ip + '"]');
            if (td) {
              td.textContent = r.ok ? translate("done") : translate(r.why || "failed");
              td.className = r.ok ? "has-text-success" : "has-text-danger";
            }
            if (r.ok) done += 1;
          });
          setFeedback(done + " / " + (result.results || []).length + " " + translate("cameras done."), done ? "success" : "danger");
        })
        .catch(function (error) { setFeedback(error.message, "danger"); })
        .finally(function () { busy = false; el("fleet_apply").disabled = false; });
    });
    document.querySelectorAll('#settings_nav [data-tab="tab-system"]').forEach(function (link) {
      link.addEventListener("click", function () { refresh().catch(function () {}); });
    });
    refresh().catch(function (error) { setFeedback(error.message, "danger"); });
  }

  // Settings -> Update & backup: scheduled off-site config backup (scripts/action.d/backup.sh)
