  // Settings page (settings.html calls EliteUI.initDashboard on every visit).
  function initDashboard() {
    var dash = byId('settings_container');
    if (!dash) return;

    function setVal(id, val) {
        var el = byId(id);
        if (!el) return;
        if (el.type === 'checkbox') {
            el.checked = !!(val === 1 || val === true || val === '1' || val === 'true');
        } else {
            el.value = (val !== undefined && val !== null) ? val : '';
        }
    }

    dash.querySelectorAll('form').forEach(function(form) {
        form.onsubmit = function(event) { event.preventDefault(); return false; };
        form.querySelectorAll('button[type="submit"]').forEach(function(button) { button.disabled = true; });
    });

    initPresenceModes(dash);
    initSchedules(dash);
    initWireguard(dash);
    initFleet(dash);
    initAutoBackup(dash);

    function applyFullConfig(res) {
        if (!window.isHostStillActive(dash)) return;
        if (!res || !res.video || !res.audio) throw new Error("Incomplete configuration response");

            // 1. Dashboard Block
            var sys = res.system || {};
            var vid = res.video || {};
            var aud = res.audio || {};
            var isp = res.isp || {};
            var osd = res.osd || {};
            var mqtt = res.mqtt || {};
            var rec = res.recording || {};
            var svc = res.services || {};
            var tel = res.telegram || {};
            var sysl = res.syslog || {};
            var periph = res.peripherals || {};

            if (byId('dash_ip')) byId('dash_ip').textContent = window.location.hostname;
            if (byId('dash_gw')) byId('dash_gw').textContent = sys.gateway || 'n/a';
            if (byId('dash_rtsp_link_0')) {
                byId('dash_rtsp_link_0').href = 'rtsp://' + window.location.hostname + ':' + (vid.rtsp_port || 554) + '/video0_unicast';
            }

            // 2. Video & Audio
            // vid/sys/aud/isp/osd/mqtt/rec/svc/tel/sysl/periph are all
            // guaranteed objects (defaulted with || {} above), so plain
            // dot access is safe here — no optional chaining needed.
            var vmain = vid.main || {};
            var vsub = vid.sub || {};
            var rsch = sys.reboot_schedule || {};
            var mguard = sys.mem_guard || {};
            var bootCfg = res.boot || {};

            setVal('video_size0', (vmain.width || 1920) + 'x' + (vmain.height || 1080));
            // 720p needs a kernel whose ISP scales the main channel (patch 0016): otherwise the choice is greyed out
            var o720 = document.querySelector('#video_size0 option[value="1280x720"]');
            if (o720) o720.disabled = vid.main_720 !== true;
            setVal('video_codec0', vmain.codec);
            setVal('fps0', vmain.fps);
            setVal('brbitrate0', vmain.bitrate);
            setVal('goplen0', vmain.gop);
            setVal('minqp0', vmain.minqp);
            setVal('maxqp0', vmain.maxqp);
            setVal('vbr0', vmain.vbr);
            setVal('qp_skip0', vmain.qp_skip !== undefined ? vmain.qp_skip : 1);

            setVal('video_size1', (vsub.width || 640) + 'x' + (vsub.height || 360));
            setVal('fps1', vsub.fps);
            setVal('brbitrate1', vsub.bitrate);
            setVal('video_codec1', vsub.codec);
            setVal('goplen1', vsub.gop);
            setVal('minqp1', vsub.minqp);
            setVal('maxqp1', vsub.maxqp);


            setVal('audio_vol', aud.volume);

            // 3. ISP & OSD
            setVal('daynightlum', isp.daynight_lum);
            setVal('nightdaylum', isp.nightday_lum);

            setVal('osdenabled', osd.enabled);
            setVal('osdtext', osd.text);
            setVal('frontcolor', osd.frontcolor);
            setVal('backcolor', osd.backcolor);
            setVal('osdalpha', osd.alpha);
            setVal('osdfontsize0', osd.fontsize0);
            setVal('osdx0', osd.x0);
            setVal('osdy0', osd.y0);

            // Sync OSD position preset select
            var osdPreset = document.getElementById('osd_position_preset');
            if (osdPreset) {
              var x = parseInt(osd.x0, 10) || 0;
              var y = parseInt(osd.y0, 10) || 0;
              if (x <= 40 && y <= 40) osdPreset.value = 'top-left';
              else if (x >= 1400 && y <= 40) osdPreset.value = 'top-right';
              else if (x <= 40 && y >= 950) osdPreset.value = 'bottom-left';
              else if (x >= 1400 && y >= 950) osdPreset.value = 'bottom-right';
              else osdPreset.value = 'custom';

              osdPreset.onchange = function() {
                var p = osdPreset.value;
                if (p === 'top-left') { setVal('osdx0', 20); setVal('osdy0', 24); }
                else if (p === 'top-right') { setVal('osdx0', 1560); setVal('osdy0', 24); }
                else if (p === 'bottom-left') { setVal('osdx0', 20); setVal('osdy0', 1030); }
                else if (p === 'bottom-right') { setVal('osdx0', 1560); setVal('osdy0', 1030); }
              };
            }
            setVal('imageflip', vid.flip);

            // 3b. Live image tuning (separate endpoint; scripts/isp-tune.sh, applied by tc100_rtsp)
            loadIspTune(dash);

            // 4. Automation
            setVal('mqtt_enabled', mqtt.enabled);
            setVal('mqtt_host', mqtt.host);
            setVal('mqtt_port', mqtt.port);
            setVal('mqtt_user', mqtt.user);
            setVal('mqtt_topic_root', mqtt.topic_root);
            setVal('mqtt_discovery', mqtt.discovery);
            if (window.tc100HaSync) window.tc100HaSync();

            setVal('mdsens', svc.motion_sens);
            setVal('sound_det_threshold', svc.sound_det_threshold);
            setVal('sound_det_enable', svc.sound_det_enable);
            setVal('motion_led', svc.motion_led);
            setVal('motion_best_shot', svc.motion_best_shot);
            setVal('motion_filter', svc.motion_filter);
            setVal('motion_filter_global_pct', svc.motion_filter_global_pct);
            setVal('motion_filter_min_ms', svc.motion_filter_min_ms);
            setVal('motion_filter_ir_hold_s', svc.motion_filter_ir_hold_s);
            setVal('motion_zone_1', svc.motion_zone_1 || '');
            setVal('motion_zone_2', svc.motion_zone_2 || '');
            setVal('motion_zone_3', svc.motion_zone_3 || '');
            setVal('motion_tripwire', svc.motion_tripwire);
            setVal('motion_tripwire_axis', svc.motion_tripwire_axis || 'x');
            setVal('motion_tripwire_pos', svc.motion_tripwire_pos);
            initMotionZones(document.getElementById('formDetect'));
            initRtspServer(document.getElementById('formRtspServer'));

            setVal('motion_activated', rec.motion_activated);
            setVal('postrec', rec.postrec);
            setVal('maxduration', rec.maxduration);
            setVal('reserved_mb', rec.reserved_mb);

            // 5. Network
            setVal('hostname', sys.hostname);
            setVal('rtsp_port', vid.rtsp_port);
            setVal('telnet_port', svc.telnet_port);
            setVal('timezone', sys.timezone);
            if (window.tcTzSync) window.tcTzSync();	// the zone list follows the stored TZ string (settings.html)
            setVal('ntp_server', sys.ntp_server);

            // 6. System & Tuning
            setVal('security_hardening', bootCfg.security_hardening);
            setVal('mem_guard_enable', mguard.enable);
            setVal('mem_guard_warn_kb', mguard.warn_kb);
            setVal('mem_guard_crit_kb', mguard.crit_kb);
            setVal('mem_guard_interval', mguard.interval);

            setVal('reboot_enable', rsch.enable);
            setVal('reboot_schedule_hour', rsch.hour);
            setVal('reboot_schedule_min', rsch.min);
            setVal('reboot_schedule_dow', rsch.dow);


            // 8. Telegram & Syslog
            setVal('telegram_enable', tel.enabled);
            // the token is not sent back (audit W6): an empty field keeps it, "-" removes it
            setVal('telegram_token', '');
            var tokEl = document.getElementById('telegram_token');
            if (tokEl) tokEl.placeholder = tel.token_set ? (window.tc100T || String)('Saved (leave empty to keep it, - to remove it)') : '123456789:ABCDEF...';
            setVal('telegram_chat_id', tel.chat_id);
            setVal('syslog_enable', sysl.enabled);
            setVal('syslog_host', sysl.host);
            setVal('syslog_port', sysl.port);
            var frig = res.frigate || {};
            setVal('frigate_url', frig.url);
            setVal('frigate_camera', frig.camera);

            // 9. Peripherals
            setVal('led_front', periph.led_front);
            setVal('led_red', periph.led_red);

            if (!window.isHostStillActive(dash)) return;
            byId('settings_load_status').textContent = 'Current settings loaded. Changes are saved only when you choose Save or Apply.';
            dash.querySelectorAll('button[type="submit"]').forEach(function(button) { button.disabled = false; });

            // Form dirty state tracking and validation
            var dirtyForms = [];
            var settingsSaveInProgress = false;
            activeDirtyForms = dirtyForms;

            function markFormDirty(form) {
                if (dirtyForms.indexOf(form) === -1) { dirtyForms.push(form); }
                updateFormSubmitButton(form);
            }

            function markFormClean(form) {
                var i = dirtyForms.indexOf(form);
                if (i !== -1) { dirtyForms.splice(i, 1); }
                updateFormSubmitButton(form);
            }

            function updateFormSubmitButton(form) {
                var submitBtn = form.querySelector('button[type="submit"]');
                if (!submitBtn) return;
                var isDirty = dirtyForms.indexOf(form) !== -1;
                if (isDirty) submitBtn.disabled = false;
                submitBtn.classList.toggle('is-loading', form.getAttribute('aria-busy') === 'true');
                if (isDirty) {
                    submitBtn.classList.add('has-background-warning-light');
                    submitBtn.title = 'Click to save changes';
                } else {
                    submitBtn.classList.remove('has-background-warning-light');
                    submitBtn.title = 'No changes to save';
                }
            }

            function validateFormField(input) {
                if (!input.type || !input.name) return true;
                var val = input.value.trim();

                // Port validation: 1-65535
                if (input.name.toLowerCase().indexOf('port') !== -1) {
                    var port = parseInt(val, 10);
                    if (val && (isNaN(port) || port < 1 || port > 65535)) {
                        input.classList.add('is-danger');
                        input.title = 'Port must be 1-65535';
                        return false;
                    }
                }

                // Hostname validation (basic: alphanumeric, dots, hyphens)
                if (input.name.toLowerCase().indexOf('hostname') !== -1) {
                    if (val && !/^[a-zA-Z0-9.-]*$/.test(val)) {
                        input.classList.add('is-danger');
                        input.title = 'Invalid hostname characters';
                        return false;
                    }
                }

                // Host fields (mqtt_host, syslog_host, ...) must accept a
                // HOSTNAME as well as an IP — otherwise mqtt_host cannot be
                // set to e.g. "homeassistant.local", which blocked the
                // documented Home Assistant quick-start. Checked before the
                // stricter IP rule below.
                if (input.name.toLowerCase().indexOf('host') !== -1) {
                    if (val && !/^[a-zA-Z0-9.-]+$/.test(val)) {
                        input.classList.add('is-danger');
                        input.title = 'Invalid hostname or IP address';
                        return false;
                    }
                } else if (/(^|_)(ip|dns\d?|gateway|netmask)(_|$)/i.test(input.name)) {
                    // Pure IP fields (dns, static ip, gateway): dotted quad or localhost.
                    if (val && !/^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(val) && val !== 'localhost') {
                        input.classList.add('is-danger');
                        input.title = 'Invalid IP address format';
                        return false;
                    }
                }

                // Number fields: non-negative
                if (input.type === 'number') {
                    if (val) {
                        var num = parseInt(val, 10);
                        var allowNeg = input.min !== '' && parseInt(input.min, 10) < 0;
                        if (isNaN(num) || (num < 0 && !allowNeg)) {
                            input.classList.add('is-danger');
                            input.title = 'Must be a positive number';
                            return false;
                        }
                    }
                }

                input.classList.remove('is-danger');
                input.title = '';
                return true;
            }

            // Set up generic form submission listeners for all dashboard forms
            dash.querySelectorAll('form').forEach(function(f) {
                f.noValidate = true; // Validate and reveal collapsed fields in the submit handler.
                // Track changes on all inputs
                var inputs = f.querySelectorAll('input, select, textarea');
                inputs.forEach(function(input) {
                    input.addEventListener('change', function() {
                        if (!validateFormField(this)) return false;
                        markFormDirty(f);
                    });
                    input.addEventListener('input', function() {
                        validateFormField(this);
                        markFormDirty(f);
                    });
                });

                // Disable submit button initially (no changes yet)
                updateFormSubmitButton(f);

                f.onsubmit = function(ev) {
                    ev.preventDefault();
                    if (settingsSaveInProgress) {
                        settingsSaveStatus(f, 'Please wait for the current save to finish.', 'pending');
                        return false;
                    }

                    // Validate all fields
                    var isValid = true;
                    this.querySelectorAll('input, select, textarea').forEach(function(input) {
                        if (!validateFormField(input) || (input.checkValidity && !input.checkValidity())) {
                            isValid = false;
                            var details = input.closest('details');
                            while (details) { details.open = true; details = details.parentElement.closest('details'); }
                            input.classList.add('is-danger');
                        }
                    });

                    if (!isValid) {
                        settingsSaveStatus(f, 'Please check the highlighted fields before saving.', 'error');
                        var invalidInput = f.querySelector('.is-danger');
                        if (invalidInput) invalidInput.focus();
                        return false;
                    }

                    var params = new URLSearchParams(new FormData(this));
                    settingsSaveInProgress = true;
                    setSettingsFormBusy(f, true);
                    saveSettingsRequest(this.action, params, function(message, kind) {
                        settingsSaveStatus(f, message, kind);
                    }).then(function(result) {
                        if (result.ok !== true || result.unconfirmed) {
                            markFormDirty(f);
                            settingsSaveStatus(f, result.message, 'warning');
                            return;
                        }
                        markFormClean(f);
                        if (result.settingsConfig) {
                            refreshSettingsVideoForms(dash, result.settingsConfig, dirtyForms);
                            result.message += ' Current video values refreshed; any other unsaved edits are kept.';
                        }
                        settingsSaveStatus(f, result.message || 'The camera confirmed the request.', 'success');
                        // Keep the draft until the asynchronous save actually succeeds.
                        try { localStorage.removeItem('dashboard_form_' + (f.id || f.action)); } catch (e) {}
                    }).catch(function(err) {
                        markFormDirty(f);
                        settingsSaveStatus(f, err.message || 'Saving failed. Your edits are kept.', 'error');
                    }).finally(function() {
                        settingsSaveInProgress = false;
                        setSettingsFormBusy(f, false);
                        updateFormSubmitButton(f);
                    });
                    return false;
                };
            });

            // Warn if user tries to leave with unsaved changes. Registered
            // ONCE (guarded) to avoid leaking a listener per Settings visit;
            // it reads activeDirtyForms so it always reflects the current
            // visit. Note: dirtyForms is an Array — the old code checked
            // `.size` (undefined on arrays) so the warning never fired.
            if (!settingsUnloadBound) {
                settingsUnloadBound = true;
                window.addEventListener('beforeunload', function(e) {
                    if (activeDirtyForms && activeDirtyForms.length > 0) {
                        e.preventDefault();
                        e.returnValue = 'You have unsaved changes. Are you sure you want to leave?';
                        return e.returnValue;
                    }
                });
            }

            // PHASE 2: Password Visibility Toggle
            dash.querySelectorAll('input[type="password"]').forEach(function(pwdInput) {
                // Wrap the field itself: restyling its parent (as this
                // used to) turned a whole card into one flex row.
                var wrap = document.createElement('span');
                wrap.className = 'v2-secret';
                wrap.style.cssText = 'position:relative;display:block;';
                pwdInput.parentNode.insertBefore(wrap, pwdInput);
                wrap.appendChild(pwdInput);
                var toggleBtn = document.createElement('button');
                toggleBtn.type = 'button';
                toggleBtn.className = 'button is-small is-light v2-secret-toggle';
                toggleBtn.style.cssText = 'position:absolute;right:4px;top:50%;transform:translateY(-50%);z-index:2;';
                toggleBtn.textContent = 'Show';
                toggleBtn.title = 'Show password';
                toggleBtn.setAttribute('aria-label', 'Show password');
                toggleBtn.onclick = function(e) {
                    e.preventDefault();
                    var isPassword = pwdInput.type === 'password';
                    pwdInput.type = isPassword ? 'text' : 'password';
                    toggleBtn.textContent = isPassword ? 'Hide' : 'Show';
                    toggleBtn.title = isPassword ? 'Hide password' : 'Show password';
                    toggleBtn.setAttribute('aria-label', toggleBtn.title);
                };
                wrap.appendChild(toggleBtn);
                pwdInput.style.paddingRight = '4.2rem';
            });

            // PHASE 2: Copy-to-Clipboard Utilities
            function copyToClipboard(text, label) {
                if (!navigator.clipboard) {
                    alert('Copy text: ' + text);
                    return;
                }
                navigator.clipboard.writeText(text).then(function() {
                    showResult('Copied: ' + label, 'is-success');
                }).catch(function() {
                    showResult('Failed to copy', 'is-danger');
                });
            }

            var ipDisplay = byId('dash_ip');
            if (ipDisplay) {
                var ipBtn = document.createElement('button');
                ipBtn.type = 'button';
                ipBtn.className = 'button is-small is-light ml-2';
                ipBtn.textContent = '📋 Copy';
                ipBtn.onclick = function(e) {
                    e.preventDefault();
                    copyToClipboard(ipDisplay.textContent, 'Device IP');
                };
                ipDisplay.parentElement.appendChild(ipBtn);
            }

            var rtspLink = byId('dash_rtsp_link_0');
            if (rtspLink) {
                var rtspBtn = document.createElement('button');
                rtspBtn.type = 'button';
                rtspBtn.className = 'button is-small is-light ml-2';
                rtspBtn.textContent = '📋 Copy URL';
                rtspBtn.onclick = function(e) {
                    e.preventDefault();
                    copyToClipboard(rtspLink.href, 'RTSP URL');
                };
                rtspLink.parentElement.appendChild(rtspBtn);
            }

            var mqttClientId = byId('mqtt_client_id');
            if (mqttClientId) {
                var mqttBtn = document.createElement('button');
                mqttBtn.type = 'button';
                mqttBtn.className = 'button is-small is-light';
                mqttBtn.textContent = '📋';
                mqttBtn.title = 'Copy MQTT Client ID';
                mqttBtn.style.marginLeft = '4px';
                mqttBtn.onclick = function(e) {
                    e.preventDefault();
                    copyToClipboard(mqttClientId.value, 'MQTT Client ID');
                };
                mqttClientId.parentElement.appendChild(mqttBtn);
            }

            // PHASE 2: Client-Side Form Caching
            var CACHE_KEY_PREFIX = 'dashboard_form_';
            var CACHE_TTL_MINUTES = 60;

            function cacheFormState(form) {
                var formId = form.id || form.action;
                var cacheData = {
                    timestamp: Date.now(),
                    values: {}
                };
                form.querySelectorAll('input, select, textarea').forEach(function(field) {
                    // Never keep passwords (Wi-Fi, MQTT, web) in the browser's storage.
                    if (field.name && field.name.indexOf('_') !== 0 && field.type !== 'password') {
                        if (field.type === 'checkbox' || field.type === 'radio') {
                            cacheData.values[field.name] = field.checked;
                        } else {
                            cacheData.values[field.name] = field.value;
                        }
                    }
                });
                try {
                    localStorage.setItem(CACHE_KEY_PREFIX + formId, JSON.stringify(cacheData));
                } catch (e) {
                    // localStorage quota exceeded or disabled, silently fail
                }
            }

            function restoreFormState(form) {
                var formId = form.id || form.action;
                try {
                    var cached = localStorage.getItem(CACHE_KEY_PREFIX + formId);
                    if (!cached) return;
                    var cacheData = JSON.parse(cached);
                    var ageMinutes = (Date.now() - cacheData.timestamp) / (1000 * 60);
                    if (ageMinutes > CACHE_TTL_MINUTES) return; // Cache expired

                    var restoredChanged = false;
                    form.querySelectorAll('input, select, textarea').forEach(function(field) {
                        if (field.name && field.type !== 'password' && cacheData.values.hasOwnProperty(field.name)) {
                            var val = cacheData.values[field.name];
                            if (field.type === 'checkbox' || field.type === 'radio') {
                                if (field.checked !== val) { restoredChanged = true; }
                                field.checked = val;
                            } else {
                                if (field.value !== val) { restoredChanged = true; }
                                field.value = val;
                            }
                        }
                    });
                    // The cached values (up to 60 min old) have just overwritten
                    // the fresh device config read into these fields. If that
                    // actually changed anything, mark the form dirty so the user
                    // SEES these are unsaved local values — otherwise stale cache
                    // was silently presented as current device state and a later
                    // save would re-POST it, reverting changes made elsewhere.
                    if (restoredChanged && typeof markFormDirty === 'function') {
                        markFormDirty(form);
                    }
                } catch (e) {
                    // JSON parse error or localStorage issue, silently fail
                }
            }

            dash.querySelectorAll('form').forEach(function(f) {
                // Restore cached state on page load
                restoreFormState(f);

                // Cache form state on every change
                f.querySelectorAll('input, select, textarea').forEach(function(field) {
                    field.addEventListener('change', function() {
                        cacheFormState(f);
                    });
                });


            });

        // (R20 D3/U2: no Reboot / Clear cache buttons here: Tools -> Reboot is the one restart, nothing to clear)
    }

    var configAge = lastFullConfig ? (Date.now() - lastFullConfigTs) : Infinity;
    var hasWarmConfig = configAge < 15000;
    if (hasWarmConfig) {
        try { applyFullConfig(lastFullConfig); } catch (e) { hasWarmConfig = false; }
    }
    if (!hasWarmConfig || configAge >= 3000) {
        if (fullConfigController) fullConfigController.abort();
        var fcCtl = new AbortController();
        fullConfigController = fcCtl;
        fetch('cgi-bin/state.cgi?cmd=fullconfig&_=' + Date.now(), { cache: 'no-store', signal: fcCtl.signal })
            .then(function(r) {
                if (!r.ok) throw new Error('API Response Error');
                return r.text();
            })
            .then(function(text) {
                try {
                    return JSON.parse(text);
                } catch (e) {
                    console.error('Malformed configuration JSON:', e, text);
                    showResult('Configuration parsing error. Check device logs.', 'is-danger');
                    throw e;
                }
            })
            .then(function(res) {
                lastFullConfig = res;
                lastFullConfigTs = Date.now();
                applyFullConfig(res);
            })
            .catch(function(e) {
                if (e && e.name === 'AbortError') return;
                console.error('Dashboard init failed', e);
                if (!hasWarmConfig && window.isHostStillActive(dash)) {
                    byId('settings_load_status').textContent = 'Settings could not be loaded. Reopen Settings to retry; saving is disabled.';
                }
            })
            .finally(function() {
                if (fullConfigController === fcCtl) fullConfigController = null;
            });
    }

    // The main statusline loop feeds these gauges too. Do not create a
    // second poller each time the Settings view is mounted.
    dashboardStatusRenderer = function(res) {
        if (!window.isHostStillActive(dash)) {
            dashboardStatusRenderer = null;
            return;
        }
        if (!res) return;
        var cpuText = byId('dash_cpu_val');
        var cpuBar = byId('dash_cpu_bar');
        if (cpuText) cpuText.textContent = res.cpu + '%';
        if (cpuBar) { cpuBar.style.width = res.cpu + '%'; cpuBar.className = 'ui-progress-bar ' + (res.cpu > 80 ? 'is-danger' : (res.cpu > 50 ? 'is-warning' : 'is-success')); }

        var memText = byId('dash_mem_val');
        var memBar = byId('dash_mem_bar');
        if (memText) memText.textContent = res.ram_percent + '%';
        if (memBar) { memBar.style.width = res.ram_percent + '%'; memBar.className = 'ui-progress-bar ' + (res.ram_percent > 90 ? 'is-danger' : (res.ram_percent > 70 ? 'is-warning' : 'is-success')); }

        var wifiText = byId('dash_wifi_val');
        var wifiBar = byId('dash_wifi_bar');
        if (wifiText) {
            var qual = (typeof res.wifi_qual === "number") ? res.wifi_qual : null;
            wifiText.textContent = qual === null ? '—' : qual + '%';
            if (wifiBar) { wifiBar.style.width = (qual === null ? 0 : qual) + '%'; wifiBar.className = 'ui-progress-bar ' + (qual < 40 ? 'is-danger' : (qual < 70 ? 'is-warning' : 'is-success')); }
        }

        if (byId('sd_readonly_warning')) byId('sd_readonly_warning').style.display = res.sd_readonly ? 'block' : 'none';
        if (byId('security_warning')) byId('security_warning').style.display = (res.default_password_active || res.setup_wizard_done === 0) ? 'block' : 'none';
    };
    if (lastStatusline) dashboardStatusRenderer(lastStatusline);
  }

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
