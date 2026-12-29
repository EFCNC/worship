/*
dialog_close.js: the same way out of every pop-up. An × at the top right, a click
outside or Escape closes it, asking first if something would be lost.

    var guard = DialogClose.attach(backdropOrDialog, {
        panel: box,               // where the × goes
        close: function() {},     // hides the pop-up
        isDirty: function() {},   // optional: true when closing would lose work
        button: existingButton    // optional: use this instead of adding an ×
    });
    guard.request();              // for Cancel buttons
*/
var DialogClose = (function() {
    var style = document.createElement('style');
    style.textContent = [
        '.dc-x{position:relative;z-index:5;float:right;width:34px;height:34px;min-width:0;margin:-4px -6px 0 0;',
        'padding:0;border:0;border-radius:50%;background:inherit;color:#9aa1ab;font:28px/1 system-ui,sans-serif;cursor:pointer}',
        '.dc-x:hover{color:#fff}',
        // Site-wide button styles (global.css) must not move or repaint these
        '.dc-x,.dc-choice{transition:none;box-shadow:none;text-transform:none}',
        '.dc-x:hover,.dc-x:active{transform:none;background:inherit}',
        '.dc-choice:hover,.dc-choice:active{transform:none;background:#101215;color:#fff}',
        '.dc-confirm{position:fixed;inset:0;z-index:10;display:grid;place-items:center;padding:16px;background:rgba(0,0,0,.6)}',
        '.dc-confirm[hidden]{display:none}',
        '.dc-box{padding:18px;border:1px solid #4a5360;border-radius:10px;background:#17191c;color:#f5f7fa;',
        'font:16px/1.45 system-ui,sans-serif;text-align:left}',
        '.dc-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:14px}',
        '.dc-choice{padding:6px 12px;border:1px solid #343941;border-radius:5px;background:#101215;color:#fff;',
        'font:14px system-ui,sans-serif;cursor:pointer}'
    ].join('');
    document.head.appendChild(style);

    function isOpen(root) {
        return root.tagName === 'DIALOG' ? root.open : root.getClientRects().length > 0;
    }

    // A <dialog> receives clicks on its backdrop as clicks on itself
    function isOutside(root, event) {
        if (event.target !== root) {
            return false;
        }
        if (root.tagName !== 'DIALOG') {
            return true;
        }
        var box = root.getBoundingClientRect();
        return event.clientX < box.left || event.clientX > box.right ||
            event.clientY < box.top || event.clientY > box.bottom;
    }

    function attach(root, options) {
        var panel = options.panel;
        var cross = options.button;
        if (!cross) {
            cross = document.createElement('button');
            cross.type = 'button';
            cross.className = 'dc-x';
            cross.setAttribute('aria-label', 'Close');
            cross.textContent = '×';
            panel.prepend(cross);
        }
        panel.tabIndex = -1;

        var confirmBox = document.createElement('div');
        confirmBox.className = 'dc-confirm';
        confirmBox.hidden = true;
        confirmBox.innerHTML =
            '<div class="dc-box" role="alertdialog" aria-label="Exit without saving changes?">' +
                'Exit without saving changes?' +
                '<div class="dc-actions">' +
                    '<button type="button" class="dc-choice">Keep editing</button>' +
                    '<button type="button" class="dc-choice">Exit</button>' +
                '</div>' +
            '</div>';
        root.appendChild(confirmBox);
        var choices = confirmBox.querySelectorAll('button');

        function reset() {
            confirmBox.hidden = true;
        }

        function close() {
            reset();
            options.close();
        }

        function keepEditing() {
            reset();
            panel.focus({ preventScroll: true });
        }

        function request() {
            if (options.isDirty && options.isDirty()) {
                confirmBox.hidden = false;
                choices[0].focus();
            } else {
                close();
            }
        }

        cross.addEventListener('click', request);
        choices[0].addEventListener('click', keepEditing);
        choices[1].addEventListener('click', close);

        // A text selection dragged out of the box must not count as a click outside
        var pressedOutside = false;
        root.addEventListener('mousedown', function(event) {
            pressedOutside = isOutside(root, event);
        });
        root.addEventListener('click', function(event) {
            if (pressedOutside && isOutside(root, event)) {
                request();
            }
        });
        root.addEventListener('cancel', function(event) {
            event.preventDefault();
            request();
        });
        document.addEventListener('keydown', function(event) {
            if (event.key !== 'Escape' || !isOpen(root)) {
                return;
            }
            event.preventDefault();
            event.stopImmediatePropagation();
            if (confirmBox.hidden) {
                request();
            } else {
                keepEditing();
            }
        }, true);

        return { request: request, reset: reset };
    }

    return { attach: attach };
})();