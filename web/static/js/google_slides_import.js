(function(window, document) {
    const config = window.googleSlidesImportConfig || {};
    const driveButton = document.getElementById('google-drive-picker');
    const linkForm = document.getElementById('google-slides-link-form');
    const linkInput = document.getElementById('google-slides-url');
    const importMode = document.getElementById('google-slides-import-mode');
    const linkSubmit = document.getElementById('google-link-submit');
    const signInButton = document.getElementById('google-link-sign-in');
    const linkImportMessage = document.getElementById('link-import-message');
    const driveImportMessage = document.getElementById('drive-import-message');
    const status = document.getElementById('import-status');
    const closeButton = document.getElementById('close-import');
    let pickerReady = false;
    let authReady = false;
    let busy = false;
    let pendingPrivateUrl = '';
    let authScriptPromise;
    let pickerScriptPromise;

    function setStatus(message, options) {
        options = options || {};
        status.textContent = message;
        status.dataset.error = options.error ? 'true' : 'false';
        status.dataset.loading = options.loading ? 'true' : 'false';
        status.setAttribute('aria-busy', options.loading ? 'true' : 'false');
    }

    function updateButtons() {
        importMode.disabled = busy;
        linkInput.disabled = busy;
        linkSubmit.disabled = busy;
        driveButton.disabled = busy || !pickerReady;
        signInButton.disabled = busy || !pendingPrivateUrl || !authReady;
    }

    function selectedImportMode() {
        return importMode.value === 'pdf' ? 'pdf' : 'live';
    }

    function setBusy(value) {
        busy = value;
        document.body.dataset.busy = value ? 'true' : 'false';
        updateButtons();
    }

    function setLinkImportMessage(message) {
        if (linkImportMessage) {
            linkImportMessage.textContent = message;
        }
    }

    function setDriveImportMessage(message) {
        if (driveImportMessage) {
            driveImportMessage.textContent = message;
        }
    }

    function loadScript(source) {
        return new Promise(function(resolve, reject) {
            const script = document.createElement('script');
            script.src = source;
            script.onload = resolve;
            script.onerror = function() {
                reject(new Error('Google Drive tools could not be loaded.'));
            };
            document.head.appendChild(script);
        });
    }

    function loadAuthScript() {
        if (!authScriptPromise) {
            authScriptPromise = loadScript('https://accounts.google.com/gsi/client');
        }
        return authScriptPromise;
    }

    function loadPickerScripts() {
        if (!pickerScriptPromise) {
            pickerScriptPromise = Promise.all([
                loadAuthScript(),
                loadScript('https://apis.google.com/js/api.js')
            ]).then(function() {
                return new Promise(function(resolve, reject) {
                    window.gapi.load('picker', {
                        callback: resolve,
                        onerror: function() {
                            reject(new Error('Google Drive picker could not be loaded.'));
                        },
                        ontimeout: function() {
                            reject(new Error('Google Drive picker took too long to load.'));
                        },
                        timeout: 10000
                    });
                });
            });
        }
        return pickerScriptPromise;
    }

    function requestAccessToken(scope) {
        return new Promise(function(resolve, reject) {
            try {
                const tokenClient = window.google.accounts.oauth2.initTokenClient({
                    client_id: config.clientId,
                    scope: scope,
                    callback: function(response) {
                        if (response.error || !response.access_token) {
                            reject(new Error(
                                response.error_description || response.error ||
                                    'Google sign-in did not provide an access token.'
                            ));
                            return;
                        }
                        resolve(response.access_token);
                    },
                    error_callback: function(error) {
                        reject(new Error(
                            error.message || 'Google sign-in could not be completed.'
                        ));
                    }
                });
                tokenClient.requestAccessToken();
            } catch (error) {
                reject(error);
            }
        });
    }

    async function postImport(body) {
        const response = await fetch(config.importAction, {
            method: 'POST',
            headers: {
                'Accept': 'application/json',
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(body)
        });
        const result = await response.json();
        if (!response.ok) {
            throw new Error(result.error || 'Google Slides import failed.');
        }
        if (!result.slide) {
            throw new Error(result.error || 'Google did not return a presentation.');
        }
        return result.slide;
    }

    function completeImport(slide) {
        setBusy(false);
        pendingPrivateUrl = '';
        signInButton.hidden = true;
        setLinkImportMessage('');
        setDriveImportMessage('');
        setStatus('Import complete. Adding slides to the presentation…', { loading: true });
        if (window.frameElement && window.parent) {
            window.parent.postMessage(
                { type: 'google-slides-import-complete', slide: slide },
                window.location.origin
            );
        }
    }

    async function importWithToken(url, scope) {
        setBusy(true);
        setLinkImportMessage('');
        setStatus('Connecting to Google…', { loading: true });
        try {
            const accessToken = await requestAccessToken(scope);
            setStatus('Importing presentation from Google…', { loading: true });
            const slide = await postImport({
                url: url,
                access_token: accessToken,
                import_mode: selectedImportMode()
            });
            linkInput.value = '';
            completeImport(slide);
        } catch (error) {
            setBusy(false);
            setLinkImportMessage(error.message || 'Could not import this presentation.');
            setStatus('');
        }
    }

    async function showPicker(accessToken) {
        const google = window.google;
        const view = new google.picker.DocsView(google.picker.ViewId.PRESENTATIONS)
            .setMimeTypes('application/vnd.google-apps.presentation');
        const pickerBuilder = new google.picker.PickerBuilder()
            .setDeveloperKey(config.apiKey)
            .setAppId(config.appId)
            .setOAuthToken(accessToken)
            .addView(view)
            .setCallback(async function(result) {
                if (result.action !== google.picker.Action.LOADED) {
                    document.documentElement.classList.remove('google-picker-open');
                }
                if (result.action === google.picker.Action.PICKED &&
                        result.docs && result.docs[0] && result.docs[0].id) {
                    setBusy(true);
                    setStatus('Importing presentation from Google Drive…', { loading: true });
                    try {
                        const slide = await postImport({
                            presentation_id: result.docs[0].id,
                            access_token: accessToken,
                            import_mode: selectedImportMode()
                        });
                        completeImport(slide);
                    } catch (error) {
                        setBusy(false);
                        setDriveImportMessage(
                            error.message || 'Could not access that presentation.'
                        );
                        setStatus('');
                    }
                } else if (result.action === google.picker.Action.CANCEL) {
                    setStatus('No presentation selected.');
                } else if (result.action !== google.picker.Action.LOADED) {
                    setStatus('Google Drive could not open the selected presentation.', {
                        error: true
                    });
                }
            });
        if (pickerBuilder.setSize) {
            pickerBuilder.setSize(
                Math.min(900, window.innerWidth),
                Math.min(760, window.innerHeight - 48)
            );
        }
        const picker = pickerBuilder.build();
        document.documentElement.classList.add('google-picker-open');
        try {
            picker.setVisible(true);
        } catch (error) {
            document.documentElement.classList.remove('google-picker-open');
            throw error;
        }
    }

    function initializePicker() {
        if (!config.clientId) {
            setStatus('Public links work without sign-in. Google sign-in is not configured.');
            return;
        }
        if (!config.apiKey || !config.appId) {
            loadAuthScript().then(function() {
                authReady = true;
                updateButtons();
                if (!busy) {
                    setStatus('Paste a public Slides link, or configure Google Drive Picker to browse Drive.');
                }
            }).catch(function(error) {
                setStatus(error.message, { error: true });
            });
            return;
        }

        setStatus('Loading Google Drive picker…', { loading: true });
        loadPickerScripts().then(function() {
            authReady = true;
            pickerReady = true;
            updateButtons();
            if (!busy) {
                setStatus('');
            }
        }).catch(function(error) {
            setStatus(error.message, { error: true });
        });
    }

    linkForm.addEventListener('submit', async function(event) {
        event.preventDefault();
        const url = linkInput.value.trim();
        if (!url || busy) {
            return;
        }
        pendingPrivateUrl = '';
        signInButton.hidden = true;
        setLinkImportMessage('');
        setBusy(true);
        setStatus('Checking access and importing presentation…', { loading: true });
        try {
            const response = await fetch(
                '/API/google-slides/public/start?url=' + encodeURIComponent(url) +
                    '&import_mode=' + encodeURIComponent(selectedImportMode()),
                { headers: { 'Accept': 'application/json' } }
            );
            const result = await response.json();
            if (result.requires_oauth) {
                pendingPrivateUrl = url;
                signInButton.hidden = !config.clientId;
                setLinkImportMessage(config.clientId ?
                    'This file is not shared publicly. Sign in with an account that can access it or try importing again after sharing.' :
                    'This Slides file is not shared publicly, and Google sign-in is not configured on this server.');
                setBusy(false);
                setStatus('');
                updateButtons();
                return;
            }
            if (!response.ok || !result.slide) {
                throw new Error(result.error || 'Google Slides import failed.');
            }
            linkInput.value = '';
            completeImport(result.slide);
        } catch (error) {
            setBusy(false);
            setLinkImportMessage(error.message || 'Could not import this presentation.');
            setStatus('');
        }
    });

    signInButton.addEventListener('click', function() {
        if (!pendingPrivateUrl || busy || !config.clientId) {
            return;
        }
        importWithToken(
            pendingPrivateUrl,
            'https://www.googleapis.com/auth/drive.readonly'
        );
    });

    driveButton.addEventListener('click', async function() {
        if (!pickerReady || busy) {
            return;
        }
        setBusy(true);
        setStatus('Connecting to Google Drive…', { loading: true });
        try {
            const accessToken = await requestAccessToken(
                'https://www.googleapis.com/auth/drive.file'
            );
            await showPicker(accessToken);
            setBusy(false);
            setStatus('Choose a presentation from Google Drive.');
        } catch (error) {
            setBusy(false);
            setDriveImportMessage(error.message || 'Google Drive could not be opened.');
            setStatus('');
        }
    });

    closeButton.addEventListener('click', function() {
        if (window.frameElement && window.parent) {
            window.parent.postMessage(
                { type: 'google-slides-import-close' },
                window.location.origin
            );
        } else {
            window.close();
        }
    });

    initializePicker();
})(window, document);
