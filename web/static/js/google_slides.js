(function(window, document) {
    let overlay;
    let frame;
    let previewFrame;
    let status;
    let activeDeckId = '';
    let loadedDeckId = '';
    let loadedMode = '';
    let pendingInsertIndex = null;
    let pendingPreserveLivePosition = false;
    let revealEventsBound = false;
    let importDialog = null;
    let importFrame = null;
    let importGuard = null;
    const deckStates = new Map();
    const syncQueues = new Map();
    const previewUrls = new Map();
    const scheduledPreviewKeys = new Set();
    let previewQueue = Promise.resolve();
    let previewCursor = null;
    let previewDatabasePromise;
    const previewDatabaseName = 'worship-google-slides';
    const previewStoreName = 'previews';

    function ensureOverlay() {
        if (overlay) {
            return;
        }

        overlay = document.createElement('div');
        overlay.id = 'google-slides-overlay';
        overlay.style.cssText = 'position:absolute;inset:0;z-index:5;display:none;overflow:hidden;background:#000;width:100%;height:100%';
        frame = document.createElement('iframe');
        frame.title = 'Google Slides';
        frame.allowFullscreen = true;
        frame.setAttribute('scrolling', 'no');
        frame.style.cssText = 'display:block;width:100%;height:100%;max-width:none;max-height:none;border:0;overflow:hidden;pointer-events:none';
        status = document.createElement('div');
        status.setAttribute('role', 'status');
        status.style.cssText = 'display:none;position:absolute;inset:0;place-content:center;color:#fff;text-align:center';
        overlay.append(frame);
        overlay.append(status);
        const revealRoot = document.querySelector('.slide-viewport > .reveal') ||
            document.querySelector('.reveal');
        if (revealRoot) {
            if (window.getComputedStyle(revealRoot).position === 'static') {
                revealRoot.style.position = 'relative';
            }
            revealRoot.append(overlay);
        } else {
            document.body.append(overlay);
        }
    }

    function getStates(clickCounts) {
        const states = [];
        clickCounts.forEach(function(clickCount, slideIndex) {
            const count = Number.isInteger(clickCount) && clickCount >= 0 ? clickCount : 0;
            for (let click = 0; click <= count; click += 1) {
                states.push({ slideIndex: slideIndex, clickCount: click });
            }
        });
        return states.length ? states : [{ slideIndex: 0, clickCount: 0 }];
    }

    function render(data, section) {
        const content = data.content || {};
        const deckId = content.import_id;
        if (!deckId) {
            throw new Error('Google Slides import is missing its ID.');
        }

        const states = getStates(content.slide_click_counts || []);
        section.dataset.googleDeck = deckId;
        states.forEach(function(state, flatStep) {
            const previewKey = deckId + ':' + flatStep;
            const step = document.createElement('section');
            step.setAttribute('order', flatStep);
            step.dataset.googleDeckId = deckId;
            step.dataset.googleFlatStep = flatStep;
            step.dataset.googleSlideIndex = state.slideIndex;
            step.dataset.googleClickCount = state.clickCount;
            step.dataset.googleSlideId = content.slide_ids &&
                content.slide_ids[state.slideIndex] || '';
            step.dataset.googleThumbnail = content.slide_thumbnails &&
                content.slide_thumbnails[state.slideIndex] || '';
            step.dataset.googleHtmlUrl = content.html_url || '';
            if (previewUrls.has(previewKey)) {
                step.dataset.googlePreview = previewUrls.get(previewKey);
            }
            section.append(step);
        });

        bindRevealEvents();
        queueSlidePreviews(deckId, content.html_url || '', section.children);
    }

    function bindRevealEvents() {
        if (revealEventsBound || !window.Reveal || typeof Reveal.on !== 'function') {
            return;
        }
        Reveal.on('ready', function() {
            showSlide(Reveal.getCurrentSlide());
        });
        Reveal.on('slidechanged', function(event) {
            showSlide(event.currentSlide);
        });
        revealEventsBound = true;
    }

    function showSlide(currentSlide) {
        ensureOverlay();
        if (!currentSlide || !currentSlide.dataset.googleDeckId) {
            overlay.style.display = 'none';
            activeDeckId = '';
            return;
        }

        const deckId = currentSlide.dataset.googleDeckId;
        const htmlUrl = currentSlide.dataset.googleHtmlUrl;
        const target = {
            flatStep: Number(currentSlide.dataset.googleFlatStep) || 0,
            slideIndex: Number(currentSlide.dataset.googleSlideIndex) || 0,
            clickCount: Number(currentSlide.dataset.googleClickCount) || 0,
        };
        activeDeckId = deckId;
        overlay.style.display = 'block';
        if (!htmlUrl) {
            frame.style.display = 'none';
            status.style.display = 'grid';
            status.textContent = 'This imported deck has no Google Slides embed. Reimport it to continue.';
            return;
        }

        frame.style.display = 'block';
        status.style.display = 'none';
        if (loadedDeckId !== deckId || loadedMode !== 'html') {
            loadedDeckId = deckId;
            loadedMode = 'html';
            frame.onload = function() {
                if (activeDeckId !== deckId || loadedMode !== 'html') {
                    return;
                }
                const frameDocument = frame.contentDocument;
                if (frameDocument) {
                    frameDocument.addEventListener('keydown', handleFrameKeydown, true);
                }
                deckStates.set(deckId, { flatStep: 0, slideIndex: 0, clickCount: 0 });
                syncToState(deckId, target);
            };
            frame.src = htmlUrl;
            return;
        }

        syncToState(deckId, target);
    }

    function handleFrameKeydown(event) {
        if (event.isTrusted === false || event.altKey || event.ctrlKey || event.metaKey) {
            return;
        }
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            const method = event.key === 'ArrowDown' ? 'navigateDown' : 'navigateUp';
            if (typeof Reveal[method] !== 'function') {
                return;
            }
            event.preventDefault();
            event.stopImmediatePropagation();
            Reveal[method]();
        }
    }

    function dispatchKey(key) {
        return dispatchKeyTo(frame, key);
    }

    function dispatchKeyTo(targetFrame, key) {
        const frameDocument = targetFrame.contentDocument;
        if (!frameDocument || !targetFrame.contentWindow) {
            return false;
        }
        const keyCodes = {
            ArrowLeft: 37,
            ArrowUp: 38,
            ArrowRight: 39,
            ArrowDown: 40,
            Enter: 13,
        };
        const keyCode = keyCodes[key] || (key.length === 1 ? key.charCodeAt(0) : 0);
        const event = new targetFrame.contentWindow.KeyboardEvent('keydown', {
            key: key,
            code: key === 'Enter' ? 'Enter' : key,
            keyCode: keyCode,
            which: keyCode,
            bubbles: true,
            cancelable: true,
        });
        frameDocument.dispatchEvent(event);
        return true;
    }

    function waitForStep() {
        return new Promise(function(resolve) {
            window.setTimeout(resolve, 50);
        });
    }

    async function sendKeys(deckId, keys, target) {
        for (const key of keys) {
            if (activeDeckId !== deckId || loadedMode !== 'html') {
                return;
            }
            if (!dispatchKey(key)) {
                console.error('Could not access the Google Slides iframe for navigation.');
                return;
            }
            await waitForStep();
        }
        deckStates.set(deckId, target);
    }

    function syncToState(deckId, target) {
        const previousSync = syncQueues.get(deckId) || Promise.resolve();
        const nextSync = previousSync.then(function() {
            return syncToStateNow(deckId, target);
        });
        const handledSync = nextSync.catch(function(error) {
            if (activeDeckId === deckId) {
                console.error('Google Slides navigation synchronization failed.', error);
            }
        });
        syncQueues.set(deckId, handledSync);
        return handledSync;
    }

    function syncToStateNow(deckId, target) {
        if (activeDeckId !== deckId || loadedMode !== 'html') {
            return;
        }
        const current = deckStates.get(deckId);
        if (current && current.flatStep === target.flatStep) {
            return;
        }

        let keys = [];
        if (!current) {
            keys = keysForJump(target);
        } else if (target.flatStep - current.flatStep === 1) {
            keys = ['ArrowRight'];
        } else if (target.flatStep - current.flatStep === -1) {
            keys = ['ArrowLeft'];
        } else if (target.slideIndex === current.slideIndex) {
            const key = target.flatStep > current.flatStep ? 'ArrowRight' : 'ArrowLeft';
            keys = Array(Math.abs(target.flatStep - current.flatStep)).fill(key);
        } else {
            keys = keysForJump(target);
        }
        return sendKeys(deckId, keys, target);
    }

    function ensurePreviewFrame() {
        if (previewFrame) {
            return previewFrame;
        }

        previewFrame = document.createElement('iframe');
        previewFrame.title = 'Google Slides preview capture';
        previewFrame.setAttribute('aria-hidden', 'true');
        previewFrame.setAttribute('tabindex', '-1');
        previewFrame.style.cssText =
            'position:fixed;left:0;top:0;width:960px;height:540px;border:0;pointer-events:none;opacity:0';
        document.body.append(previewFrame);
        return previewFrame;
    }

    function loadPreviewFrame(url) {
        const captureFrame = ensurePreviewFrame();
        if (captureFrame.dataset.googleHtmlUrl === url &&
                captureFrame.contentDocument && captureFrame.contentDocument.readyState === 'complete') {
            return Promise.resolve();
        }
        return new Promise(function(resolve, reject) {
            captureFrame.onload = resolve;
            captureFrame.onerror = reject;
            captureFrame.dataset.googleHtmlUrl = url;
            captureFrame.src = url;
        });
    }

    function waitForPreviewToSettle(captureFrame) {
        const doc = captureFrame.contentDocument;
        const win = captureFrame.contentWindow;
        if (!doc || !doc.body || !win || !win.MutationObserver) {
            return new Promise(function(resolve) {
                window.setTimeout(resolve, 300);
            });
        }

        return new Promise(function(resolve) {
            const startedAt = Date.now();
            let changedAt = startedAt;
            const observer = new win.MutationObserver(function() {
                changedAt = Date.now();
            });
            observer.observe(doc.body, {
                attributes: true,
                childList: true,
                subtree: true,
                attributeFilter: ['class', 'style'],
            });
            const check = function() {
                const now = Date.now();
                const animations = doc.body.getAnimations ?
                    doc.body.getAnimations({ subtree: true }) : [];
                const animating = animations.some(function(animation) {
                    return animation.playState === 'running';
                });
                if (now - startedAt >= 5000 ||
                        (now - startedAt >= 250 && now - changedAt >= 120 && !animating)) {
                    observer.disconnect();
                    resolve();
                    return;
                }
                window.setTimeout(check, 30);
            };
            check();
        });
    }

    function findPreviewSource(captureFrame, step) {
        const doc = captureFrame.contentDocument;
        const win = captureFrame.contentWindow;
        if (!doc || !win) {
            return null;
        }

        const sources = Array.from(doc.querySelectorAll(
            '.punch-viewer-svgpage-svgcontainer svg'
        ));
        const slideId = step.slideId;
        if (slideId) {
            const matchingSource = sources.find(function(source) {
                return [source].concat(
                    Array.from(source.querySelectorAll('[id]'))
                ).some(function(element) {
                    return element.id === slideId || element.id.startsWith(slideId + '.');
                });
            });
            if (matchingSource) {
                return matchingSource;
            }
            return null;
        }

        const hit = doc.elementFromPoint(win.innerWidth / 2, win.innerHeight / 2);
        return (hit && sources.find(function(source) {
            return source.contains(hit);
        })) || (sources.length === 1 ? sources[0] : null);
    }

    async function waitForPreviewSource(captureFrame, step) {
        const startedAt = Date.now();
        while (Date.now() - startedAt < 5000) {
            const source = findPreviewSource(captureFrame, step);
            if (source) {
                return source;
            }
            await new Promise(function(resolve) {
                window.setTimeout(resolve, 50);
            });
        }
        return null;
    }

    function capturePreview(step, source) {
        if (!source) {
            console.warn(
                'Google Slides preview SVG was not available for step ' +
                step.flatStep + '.'
            );
            return null;
        }

        const preview = source.cloneNode(true);
        preview.removeAttribute('width');
        preview.removeAttribute('height');
        preview.setAttribute('preserveAspectRatio', 'xMidYMid meet');
        preview.setAttribute('aria-hidden', 'true');
        preview.querySelectorAll('script, foreignObject').forEach(function(element) {
            element.remove();
        });
        [preview].concat(Array.from(preview.querySelectorAll('*'))).forEach(function(element) {
            Array.from(element.attributes).forEach(function(attribute) {
                if (attribute.name.toLowerCase().startsWith('on')) {
                    element.removeAttribute(attribute.name);
                }
            });
        });

        return preview.outerHTML;
    }

    function getPreviewDatabase() {
        if (!window.indexedDB) {
            return Promise.resolve(null);
        }
        if (!previewDatabasePromise) {
            previewDatabasePromise = new Promise(function(resolve, reject) {
                const request = window.indexedDB.open(previewDatabaseName, 1);
                request.onupgradeneeded = function() {
                    if (!request.result.objectStoreNames.contains(previewStoreName)) {
                        request.result.createObjectStore(previewStoreName, { keyPath: 'key' });
                    }
                };
                request.onsuccess = function() {
                    resolve(request.result);
                };
                request.onerror = function() {
                    reject(request.error || new Error('Could not open preview storage.'));
                };
            }).catch(function(error) {
                previewDatabasePromise = null;
                throw error;
            });
        }
        return previewDatabasePromise;
    }

    async function deleteCachedPreviews(deckId) {
        let database;
        try {
            database = await getPreviewDatabase();
        } catch (error) {
            console.error('Google Slides preview cache could not be opened.', error);
            return;
        }
        if (!database) {
            return;
        }

        await new Promise(function(resolve, reject) {
            const transaction = database.transaction(previewStoreName, 'readwrite');
            const store = transaction.objectStore(previewStoreName);
            const request = store.openCursor();
            request.onsuccess = function() {
                const cursor = request.result;
                if (!cursor) {
                    return;
                }
                const key = String(cursor.key);
                if (key.startsWith(deckId + ':') ||
                        key.startsWith('v' + previewFormatVersion + ':' + deckId + ':')) {
                    cursor.delete();
                }
                cursor.continue();
            };
            request.onerror = function() {
                reject(request.error || new Error('Could not delete cached previews.'));
            };
            transaction.oncomplete = resolve;
            transaction.onerror = function() {
                reject(transaction.error || new Error('Could not delete cached previews.'));
            };
        }).catch(function(error) {
            console.error('Google Slides preview cache could not be deleted.', error);
        });
    }

    function clearPreviewUrls(deckId) {
        previewUrls.forEach(function(url, key) {
            if (key.startsWith(deckId + ':') ||
                    key.startsWith('v' + previewFormatVersion + ':' + deckId + ':')) {
                URL.revokeObjectURL(url);
                previewUrls.delete(key);
            }
        });
    }

    function getPreviewKey(target) {
        return target.deckId + ':' + target.flatStep;
    }

    async function readCachedPreviews(targets) {
        let database;
        try {
            database = await getPreviewDatabase();
        } catch (error) {
            console.error('Google Slides preview cache could not be opened.', error);
            return new Map();
        }
        if (!database || !targets.length) {
            return new Map();
        }

        return new Promise(function(resolve, reject) {
            const transaction = database.transaction(previewStoreName, 'readonly');
            const store = transaction.objectStore(previewStoreName);
            const cached = new Map();
            let remaining = targets.length;
            targets.forEach(function(target) {
                const key = getPreviewKey(target);
                const request = store.get(key);
                request.onsuccess = function() {
                    if (request.result) {
                        cached.set(key, request.result);
                    }
                    remaining -= 1;
                    if (!remaining) {
                        resolve(cached);
                    }
                };
                request.onerror = function() {
                    reject(request.error || new Error('Could not read a preview.'));
                };
            });
            transaction.onerror = function() {
                reject(transaction.error || new Error('Could not read cached previews.'));
            };
        }).catch(function(error) {
            console.error('Google Slides previews could not be read from cache.', error);
            return new Map();
        });
    }

    async function writeCachedPreview(target, svg) {
        let database;
        try {
            database = await getPreviewDatabase();
        } catch (error) {
            console.error('Google Slides preview cache could not be opened.', error);
            return;
        }
        if (!database) {
            return;
        }
        await new Promise(function(resolve, reject) {
            const transaction = database.transaction(previewStoreName, 'readwrite');
            transaction.objectStore(previewStoreName).put({
                key: getPreviewKey(target),
                slideId: target.slideId,
                svg: svg,
            });
            transaction.oncomplete = resolve;
            transaction.onerror = function() {
                reject(transaction.error || new Error('Could not save a preview.'));
            };
            transaction.onabort = function() {
                reject(transaction.error || new Error('Could not save a preview.'));
            };
        }).catch(function(error) {
            console.error('Google Slides preview could not be saved to cache.', error);
        });
    }

    function previewUrlForSvg(svg) {
        return URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }));
    }

    function publishPreview(target, previewUrl) {
        const previewKey = getPreviewKey(target);
        const oldPreview = previewUrls.get(previewKey);
        if (oldPreview) {
            URL.revokeObjectURL(oldPreview);
        }
        previewUrls.set(previewKey, previewUrl);
        if (target.step) {
            target.step.dataset.googlePreview = previewUrl;
        }
        if (document.querySelectorAll) {
            document.querySelectorAll('[data-google-deck-id][data-google-flat-step]')
                .forEach(function(step) {
                    if (step.dataset.googleDeckId === target.deckId &&
                            Number(step.dataset.googleFlatStep) === target.flatStep) {
                        step.dataset.googlePreview = previewUrl;
                    }
                });
        }
        document.dispatchEvent(new CustomEvent('google-slides:preview', {
            detail: {
                deckId: target.deckId,
                flatStep: target.flatStep,
                previewUrl: previewUrl,
            },
        }));
    }

    function enqueuePreviewBatch(deckId, htmlUrl, targets) {
        if (!targets.length) {
            return;
        }
        previewQueue = previewQueue.then(async function() {
            const captureFrame = ensurePreviewFrame();
            const previousUrl = captureFrame.dataset.googleHtmlUrl;
            await loadPreviewFrame(htmlUrl);
            if (previousUrl !== htmlUrl) {
                previewCursor = null;
            }
            for (const target of targets) {
                const key = getPreviewKey(target);
                try {
                    if (previewUrls.has(key)) {
                        continue;
                    }
                    const keys = keysToTarget(previewCursor, target);
                    for (const key of keys) {
                        if (!dispatchKeyTo(captureFrame, key)) {
                            throw new Error('Could not access the Google Slides preview iframe.');
                        }
                        await waitForStep();
                    }
                    await waitForPreviewToSettle(captureFrame);
                    const source = await waitForPreviewSource(captureFrame, target);
                    const svg = capturePreview(target, source);
                    if (svg) {
                        publishPreview(target, previewUrlForSvg(svg));
                        await writeCachedPreview(target, svg);
                    }
                    previewCursor = target;
                } catch (error) {
                    console.error(
                        'Google Slides preview capture failed for step ' + target.flatStep + '.',
                        error
                    );
                } finally {
                    scheduledPreviewKeys.delete(key);
                }
            }
        }).catch(function(error) {
            targets.forEach(function(target) {
                scheduledPreviewKeys.delete(getPreviewKey(target));
            });
            console.error('Google Slides preview capture failed.', error);
        });
    }

    function keysToTarget(previous, target) {
        if (!previous || previous.deckId !== target.deckId ||
                previous.slideIndex !== target.slideIndex) {
            return keysForJump(target);
        }
        const difference = target.clickCount - previous.clickCount;
        const key = difference >= 0 ? 'ArrowRight' : 'ArrowLeft';
        return Array(Math.abs(difference)).fill(key);
    }

    function queueMissingPreviews(deckId, htmlUrl, targets) {
        if (!htmlUrl) {
            return;
        }
        const missing = targets.filter(function(target) {
            const key = getPreviewKey(target);
            if (previewUrls.has(key) || scheduledPreviewKeys.has(key)) {
                return false;
            }
            scheduledPreviewKeys.add(key);
            return true;
        });
        if (!missing.length) {
            return;
        }

        const getCurrentSlide = window.Reveal && window.Reveal.getCurrentSlide;
        let currentIndex = typeof getCurrentSlide === 'function' ?
            missing.findIndex(function(target) {
                return target.step === getCurrentSlide.call(window.Reveal);
            }) : -1;
        if (currentIndex < 0) {
            currentIndex = 0;
        }
        const priority = [currentIndex, currentIndex + 1, currentIndex - 1]
            .filter(function(index, position, indexes) {
                return index >= 0 && index < missing.length && indexes.indexOf(index) === position;
            })
            .map(function(index) { return missing[index]; });
        const priorityKeys = new Set(priority.map(getPreviewKey));
        const remaining = missing.filter(function(target) {
            return !priorityKeys.has(getPreviewKey(target));
        });
        enqueuePreviewBatch(deckId, htmlUrl, priority);
        if (remaining.length) {
            const enqueueRemaining = function() {
                enqueuePreviewBatch(deckId, htmlUrl, remaining);
            };
            if (window.requestIdleCallback) {
                window.requestIdleCallback(enqueueRemaining, { timeout: 1000 });
            } else {
                window.setTimeout(enqueueRemaining, 250);
            }
        }
    }

    function queueSlidePreviews(deckId, htmlUrl, steps) {
        const targets = Array.from(steps).map(function(step) {
            return {
                deckId: deckId,
                flatStep: Number(step.dataset.googleFlatStep),
                slideIndex: Number(step.dataset.googleSlideIndex),
                clickCount: Number(step.dataset.googleClickCount),
                slideId: step.dataset.googleSlideId || '',
                step: step,
            };
        });
        if (!targets.length) {
            return;
        }
        readCachedPreviews(targets).then(function(cached) {
            const missing = [];
            targets.forEach(function(target) {
                const record = cached.get(getPreviewKey(target));
                if (record && typeof record.svg === 'string' &&
                        record.slideId === target.slideId) {
                    publishPreview(target, previewUrlForSvg(record.svg));
                } else {
                    missing.push(target);
                }
            });
            queueMissingPreviews(deckId, htmlUrl, missing);
        });
    }

    function keysForJump(target) {
        const keys = [];
        String(target.slideIndex + 1).split('').forEach(function(number) {
            keys.push(number);
        });
        keys.push('Enter');
        for (let click = 0; click < target.clickCount; click += 1) {
            keys.push('ArrowRight');
        }
        return keys;
    }

    // Closing loses a typed link, or an import that is still running
    function importIsUnsaved() {
        const page = importFrame.contentDocument;
        const input = page && page.getElementById('google-slides-url');
        return Boolean(input && (input.value.trim() || page.body.dataset.busy === 'true'));
    }

    function guardImportDialog(closeButton) {
        const close = function() { importDialog.close(); };
        // Other pages using this file may not load dialog_close.js
        if (!window.DialogClose) {
            closeButton.addEventListener('click', close);
            return;
        }
        importGuard = window.DialogClose.attach(importDialog, {
            panel: importDialog,
            button: closeButton,
            close: close,
            isDirty: importIsUnsaved
        });
        // Key presses inside the frame never reach this page
        importFrame.addEventListener('load', function() {
            const page = importFrame.contentDocument;
            if (!page) {
                return;
            }
            page.addEventListener('keydown', function(event) {
                if (event.key === 'Escape') {
                    event.preventDefault();
                    importGuard.request();
                }
            });
        });
    }

    function beginImport(options) {
        options = options || {};
        pendingInsertIndex = options.appendAtEnd ? slides.length : Math.max(0, pos + 1);
        pendingPreserveLivePosition = options.preserveLivePosition === true;
        if (!importDialog) {
            importDialog = document.createElement('dialog');
            importDialog.className = 'google-slides-import-dialog';
            importDialog.setAttribute('aria-label', 'Import slides');
            const closeButton = document.createElement('button');
            closeButton.type = 'button';
            closeButton.className = 'google-slides-import-close';
            closeButton.setAttribute('aria-label', 'Close import dialog');
            importFrame = document.createElement('iframe');
            importFrame.title = 'Import slides';
            importFrame.src = '/API/google-slides/import';
            importDialog.append(closeButton, importFrame);
            importDialog.addEventListener('close', function() {
                if (importGuard) {
                    importGuard.reset();
                }
                pendingInsertIndex = null;
                pendingPreserveLivePosition = false;
            });
            document.body.append(importDialog);
            guardImportDialog(closeButton);
        }
        importFrame.src = '/API/google-slides/import';
        importDialog.showModal();
        importFrame.contentWindow.focus();
    }

    window.addEventListener('message', function(event) {
        if (event.origin !== window.location.origin || !event.data ||
                !importFrame || event.source !== importFrame.contentWindow) {
            return;
        }
        if (event.data.type === 'google-slides-import-close') {
            if (importGuard) {
                importGuard.request();
            } else {
                importDialog.close();
            }
            return;
        }
        if (event.data.type !== 'google-slides-import-complete' ||
                !event.data.slide || pendingInsertIndex === null ||
                typeof slides === 'undefined' || !Array.isArray(slides)) {
            return;
        }

        const insertionIndex = Math.min(pendingInsertIndex, slides.length);
        const preserveLivePosition = pendingPreserveLivePosition;
        const currentSlide = preserveLivePosition ? slides[pos] : null;
        const currentOrder = preserveLivePosition ? order : 0;
        slides.splice(insertionIndex, 0, event.data.slide);
        if (!preserveLivePosition) {
            pos = insertionIndex;
            order = 0;
        }
        importDialog.close();
        window.requestAnimationFrame(function() {
            const reveal = window.Reveal;
            if (!reveal) {
                return;
            }
            if (typeof reveal.focus === 'function') {
                reveal.focus();
            }
            if (typeof reveal.getRevealElement === 'function') {
                const revealElement = reveal.getRevealElement();
                revealElement.tabIndex = -1;
                revealElement.focus();
            }
            if (preserveLivePosition) {
                pos = slides.indexOf(currentSlide);
                order = currentOrder;
                reveal.slide(pos, order);
            }
        });
        if (typeof update_json === 'function') {
            update_json();
        }
        if (event.data.slide.content.import_warning) {
            window.alert(event.data.slide.content.import_warning);
        }
    });

    window.GoogleSlides = {
        beginImport: beginImport,
        render: render,
        deleteImportAssets: async function(slide) {
            const content = slide && slide.content;
            let importId = slide && (slide.import_id ||
                (content && content.import_id));
            if (!importId && Array.isArray(content)) {
                for (const page of content) {
                    const match = String(page && page.image_url || '').match(
                        /\/static\/google-slides\/([a-f0-9]{32})\//
                    );
                    if (match) {
                        importId = match[1];
                        break;
                    }
                }
            }
            if (!importId || !/^[a-f0-9]{32}$/.test(importId)) {
                return;
            }
            clearPreviewUrls(importId);
            try {
                await window.fetch('/API/google-slides/import/' + importId, {
                    method: 'DELETE',
                });
            } catch (error) {
                console.error('Google Slides import assets could not be deleted.', error);
            }
            await deleteCachedPreviews(importId);
        },
        refresh: function() {
            if (window.Reveal && typeof Reveal.getCurrentSlide === 'function') {
                showSlide(Reveal.getCurrentSlide());
            }
        },
    };
})(window, document);