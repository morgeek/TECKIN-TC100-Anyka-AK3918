  function initAutoBackup(dash) {
    var card = dash.querySelector("#auto_backup_card");
    if (!card) return;
    var translate = window.tc100T || function (s) { return s; };
    var el = function (id) { return card.querySelector("#" + id); };
    var busy = false;

    function setFb(msg, kind) {
      var fb = el("bk_feedback");
      if (!fb) return;
      fb.textContent = msg || "";
      fb.className = "help mt-2" + (kind ? " has-text-" + kind : "");
    }

    function refresh() {
      return fetch("cgi-bin/action.cgi?cmd=backup_info&format=json&_=" + Date.now(), { cache: "no-store" })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          var b = d && d.backup;
          if (!b) return;
          el("bk_enable").checked = b.enable === 1 || b.enable === true;
          el("bk_url").value = b.url || "";
          el("bk_sigv4").value = b.sigv4 || "";
          el("bk_secrets").checked = b.include_secrets === 1 || b.include_secrets === true;
          el("bk_auth").value = "";
          var ah = el("bk_auth_help");
          if (ah) ah.textContent = (b.auth_set ? translate("A login is saved. ") : "") + translate("Empty keeps the saved login; a single - removes it.");
          var st = el("bk_status");
          if (st) st.textContent = translate("Last backup:") + " " + (b.status || "never");
        });
    }

    function post(cmd, vals) {
      var body = new URLSearchParams();
      Object.keys(vals || {}).forEach(function (k) { body.set(k, vals[k]); });
      return csrfFetch("cgi-bin/action.cgi?cmd=" + cmd + "&format=json", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: body.toString()
      }).then(function (r) { return r.json(); }).then(function (res) {
        if (!res || !res.ok) throw new Error((res && res.error) || translate("Request failed."));
        return res;
      });
    }

    el("bk_save").addEventListener("click", function () {
      if (busy) return;
      busy = true;
      post("backup_save", {
        backup_enable: el("bk_enable").checked ? "1" : "0",
        backup_url: el("bk_url").value.trim(),
        backup_auth: el("bk_auth").value,
        backup_sigv4: el("bk_sigv4").value.trim(),
        backup_include_secrets: el("bk_secrets").checked ? "1" : "0"
      }).then(function () { return refresh().then(function () { setFb(translate("Backup settings saved."), "success"); }); })
        .catch(function (e) { setFb(e.message, "danger"); })
        .finally(function () { busy = false; });
    });

    el("bk_run").addEventListener("click", function () {
      if (busy) return;
      busy = true;
      setFb(translate("Uploading backup…"), "info");
      post("backup_run", {})
        .then(function () { return refresh().then(function () { setFb(translate("Backup uploaded."), "success"); }); })
        .catch(function (e) { setFb(translate(e.message), "danger"); })
        .finally(function () { busy = false; });
    });

    document.querySelectorAll('#settings_nav [data-tab="tab-backup"]').forEach(function (link) {
      link.addEventListener("click", function () { refresh().catch(function () {}); });
    });
    refresh().catch(function () {});
  }

  // Settings → Update & backup: named configuration presets.
  function initPresets() {
    var presetsContainer = byId('tab-backup');
    if (!presetsContainer) return;

    var presetDropdown = byId('preset_dropdown');
    var presetNameInput = byId('preset_name_input');
    var btnLoadPreset = byId('btn_load_preset');
    var btnSavePreset = byId('btn_save_preset');
    var btnRefreshPresets = byId('btn_refresh_presets');
    var btnExportConfig = byId('btn_export_config');
    var btnImportConfig = byId('btn_import_config');
    var importFileInput = byId('import_file_input');
    var presetsTable = byId('presets_table');
    var presetsTbody = byId('presets_tbody');
    var presetsEmpty = byId('presets_empty');

    var currentConfig = null;

    function refreshPresetList() {
        fetch('cgi-bin/state.cgi?cmd=list_presets&format=json&_=' + Date.now())
            .then(function(r) { return r.json(); })
            .then(function(res) {
                if (!res || !res.presets) return;

                presetDropdown.innerHTML = '<option value="">-- Select a preset --</option>';
                presetsTbody.innerHTML = '';

                if (res.presets.length === 0) {
                    presetsTable.style.display = 'none';
                    presetsEmpty.style.display = 'block';
                } else {
                    presetsTable.style.display = 'table';
                    presetsEmpty.style.display = 'none';

                    res.presets.forEach(function(p) {
                        var opt = document.createElement('option');
                        opt.value = p.name;
                        opt.textContent = p.name;
                        presetDropdown.appendChild(opt);

                        var tr = document.createElement('tr');
                        var nameCell = document.createElement('td');
                        nameCell.textContent = p.name;
                        var actionsCell = document.createElement('td');
                        var deleteBtn = document.createElement('button');
                        deleteBtn.type = 'button';
                        deleteBtn.className = 'button is-danger is-small';
                        deleteBtn.textContent = 'Delete';
                        deleteBtn.onclick = function(e) {
                            e.preventDefault();
                            if (!confirm('Delete preset "' + p.name + '"?')) return;
                            csrfFetch('cgi-bin/action.cgi?cmd=delete_preset&name=' + encodeURIComponent(p.name), { method: 'POST' })
                                .then(function() {
                                    showResult('Preset deleted', 'is-success');
                                    refreshPresetList();
                                })
                                .catch(function(e) { showResult('Error deleting preset', 'is-danger'); });
                        };
                        actionsCell.appendChild(deleteBtn);
                        tr.appendChild(nameCell);
                        tr.appendChild(actionsCell);
                        presetsTbody.appendChild(tr);
                    });
                }
            })
            .catch(function(e) { console.error('Failed to refresh preset list', e); });
    }

    function captureCurrentConfig() {
        var forms = document.querySelectorAll('#settings_container form');
        var config = {};

        forms.forEach(function(form) {
            var inputs = form.querySelectorAll('input, select, textarea');
            inputs.forEach(function(inp) {
                if (inp.name) {
                    if (inp.type === 'checkbox') {
                        config[inp.name] = inp.checked ? 1 : 0;
                    } else {
                        config[inp.name] = inp.value;
                    }
                }
            });
        });

        return config;
    }

    function applyConfig(config) {
        if (!config) return Promise.reject('No config');

        var forms = document.querySelectorAll('#settings_container form');
        var promise = Promise.resolve();

        forms.forEach(function(form) {
            var formData = new FormData();
            var inputs = form.querySelectorAll('input, select, textarea');
            var hasChanges = false;

            inputs.forEach(function(inp) {
                if (inp.name && config[inp.name] !== undefined) {
                    var newVal = config[inp.name];
                    if (inp.type === 'checkbox') {
                        inp.checked = newVal === 1 || newVal === '1' || newVal === true;
                    } else {
                        inp.value = newVal;
                    }
                    formData.append(inp.name, newVal);
                    hasChanges = true;
                }
            });

            if (hasChanges) {
                var action = form.getAttribute('action');
                if (action) {
                    promise = promise.then(function() {
                        return csrfFetch(action, { method: 'POST', body: formData });
                    });
                }
            }
        });

        return promise;
    }

    if (btnLoadPreset) {
        btnLoadPreset.onclick = function(e) {
            e.preventDefault();
            var presetName = presetDropdown.value;
            if (!presetName) {
                showResult('Select a preset first', 'is-warning');
                return;
            }

            if (!confirm('Load preset "' + presetName + '"? Current unsaved changes will be lost.')) return;

            fetch('cgi-bin/state.cgi?cmd=load_preset&format=json&name=' + encodeURIComponent(presetName) + '&_=' + Date.now())
                .then(function(r) { return r.json(); })
                .then(function(res) {
                    if (!res || !res.preset) throw new Error('Invalid preset');
                    return applyConfig(res.preset.settings || res.preset);
                })
                .then(function() {
                    showResult('Preset "' + presetName + '" loaded', 'is-success');
                })
                .catch(function(e) {
                    console.error('Failed to load preset', e);
                    showResult('Error loading preset', 'is-danger');
                });
        };
    }

    if (btnSavePreset) {
        btnSavePreset.onclick = function(e) {
            e.preventDefault();
            var presetName = presetNameInput.value.trim();
            if (!presetName) {
                showResult('Enter a preset name', 'is-warning');
                return;
            }

            var config = captureCurrentConfig();
            var presetData = JSON.stringify({ name: presetName, settings: config, timestamp: Math.floor(Date.now() / 1000) });

            csrfFetch('cgi-bin/action.cgi?cmd=save_preset&name=' + encodeURIComponent(presetName), {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                body: 'data=' + encodeURIComponent(presetData)
            })
                .then(function() {
                    showResult('Preset "' + presetName + '" saved', 'is-success');
                    presetNameInput.value = '';
                    refreshPresetList();
                })
                .catch(function(e) {
                    console.error('Failed to save preset', e);
                    showResult('Error saving preset', 'is-danger');
                });
        };
    }

    if (btnRefreshPresets) {
        btnRefreshPresets.onclick = function(e) {
            e.preventDefault();
            refreshPresetList();
        };
    }

    if (btnExportConfig) {
        btnExportConfig.onclick = function(e) {
            e.preventDefault();
            var config = captureCurrentConfig();
            var blob = new Blob([JSON.stringify(config, null, 2)], { type: 'application/json' });
            var url = URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url;
            a.download = 'config-' + new Date().toISOString().split('T')[0] + '.json';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        };
    }

    if (btnImportConfig) {
        btnImportConfig.onclick = function(e) {
            e.preventDefault();
            importFileInput.click();
        };
    }

    if (importFileInput) {
        importFileInput.onchange = function(e) {
            var file = e.target.files[0];
            if (!file) return;

            var reader = new FileReader();
            reader.onload = function(evt) {
                try {
                    var config = JSON.parse(evt.target.result);
                    applyConfig(config)
                        .then(function() {
                            showResult('Configuration imported and applied', 'is-success');
                        })
                        .catch(function(err) {
                            showResult('Error applying imported config', 'is-danger');
                        });
                } catch (err) {
                    showResult('Invalid JSON file', 'is-danger');
                }
            };
            reader.readAsText(file);
            importFileInput.value = '';
        };
    }

    // Initialize preset list on load
    refreshPresetList();
  }
