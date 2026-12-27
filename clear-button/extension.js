// GNOME puts the Clear button of the notification list at the bottom left and has no setting
// for it. This extension moves the button to the bottom right.

import Clutter from 'gi://Clutter';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

export default class ClearButtonExtension extends Extension {
    enable() {
        this._button = Main.panel.statusArea.dateMenu._messageList._clearButton;
        this._button.x_align = Clutter.ActorAlign.END;
    }

    disable() {
        this._button.x_align = Clutter.ActorAlign.START;
        this._button = null;
    }
}
