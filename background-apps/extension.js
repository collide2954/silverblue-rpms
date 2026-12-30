// GNOME fills its Background Apps menu from the desktop portal, and the portal knows only
// Flatpaks. This extension adds the apps of this repository that run without a window.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

// The menu entry of each app, its main program and the command that ends it. An app without
// a command gets SIGTERM, on which Electron apps quit in the normal way.
const APPS = {
    'bitwarden': {program: '/usr/lib/bitwarden/bitwarden-app'},
    'com.anthropic.Claude': {program: '/usr/lib/claude-desktop/claude-desktop'},
    'io.github.collide2954.Lamplight': {program: '/usr/bin/lamplight'},
    'com.nextcloud.desktopclient.nextcloud': {
        program: '/usr/lib/nextcloud-client/bin/nextcloud',
        quit: ['/usr/bin/nextcloud', '--quit'],
    },
    'org.telegram.desktop': {
        program: '/usr/lib/telegram-desktop/Telegram',
        quit: ['/usr/bin/Telegram', '-quit'],
    },
    'signal-desktop': {program: '/usr/lib/signal-desktop/signal-desktop'},
    'spotify': {
        program: '/usr/lib/spotify-client/spotify',
        // Spotify ignores SIGTERM.
        quit: ['/usr/bin/gdbus', 'call', '--session', '--dest=org.mpris.MediaPlayer2.spotify',
            '--object-path=/org/mpris/MediaPlayer2', '--method=org.mpris.MediaPlayer2.Quit'],
    },
};
const QUIT_CHECK_MS = 250;
const QUIT_CHECKS = 20;

const decoder = new TextDecoder();

function readProc(pid, file) {
    try {
        return decoder.decode(GLib.file_get_contents(`/proc/${pid}/${file}`)[1]);
    } catch {
        return ''; // The process has ended.
    }
}

// Return the main process of each app that runs, as a map from the menu entry to the process.
function findRunning() {
    const apps = new Map(Object.entries(APPS)
        .map(([id, {program}]) => [GLib.path_get_basename(program), {id, program}]));
    const found = new Map();
    const proc = GLib.Dir.open('/proc', 0);
    for (let pid = proc.read_name(); pid !== null; pid = proc.read_name()) {
        if (!/^\d+$/.test(pid))
            continue;
        // Chromium can replace the zero bytes between the arguments with spaces.
        const args = readProc(pid, 'cmdline').split(/[\0 ]/);
        const app = apps.get(args[0].replace(/^.*\//, ''));
        // The helpers of Chromium are the same program with a type.
        if (!app || args.some(arg => arg.startsWith('--type=')))
            continue;
        let program = args[0];
        try {
            program = GLib.file_read_link(`/proc/${pid}/exe`);
        } catch {
            // Bitwarden hides this link, but starts with its full path.
        }
        if (program === app.program)
            found.set(Number(pid), app.id);
    }
    proc.close();

    const running = new Map();
    for (const [pid, id] of found) {
        const parent = Number(readProc(pid, 'status').match(/^PPid:\s*(\d+)/m)?.[1]);
        if (found.get(parent) !== id)
            running.set(id, pid);
    }
    return running;
}

export default class BackgroundAppsExtension extends Extension {
    enable() {
        this._apps = [];
        this._timers = new Set();
        this._quickSettings = Main.panel.statusArea.quickSettings;
        // The list is on screen only while this menu is open, so there is no need to watch
        // the processes at other times.
        this._quickSettings.menu.connectObject('open-state-changed',
            (menu, isOpen) => isOpen && this._refresh(), this);
    }

    disable() {
        this._quickSettings.menu.disconnectObject(this);
        this._quickSettings = null;
        this._timers.forEach(timer => GLib.source_remove(timer));
        this._timers = null;
        this._apps = null;
        if (this._toggle) {
            delete this._toggle._sync;
            delete this._toggle._proxy;
            this._toggle._proxy = this._portal;
            this._toggle._sync();
        }
        this._toggle = null;
        this._portal = null;
    }

    _refresh() {
        // GNOME creates its quick settings some time after the start.
        if (!this._toggle && !this._extendToggle())
            return;
        const withWindow = new Set(global.get_window_actors()
            .map(actor => actor.meta_window.get_pid()));
        const system = Shell.AppSystem.get_default();
        this._apps = [...findRunning()]
            .filter(([id, pid]) => !withWindow.has(pid) &&
                !system.lookup_app(`${id}.desktop`)?.get_n_windows())
            .map(([id]) => ({app_id: new GLib.Variant('s', id)}));
        this._toggle._sync();
    }

    // Let the menu of GNOME read our apps after those of the portal. It then sorts, counts and
    // shows them like its own.
    _extendToggle() {
        const toggle = this._quickSettings._backgroundApps?.quickSettingsItems[0];
        if (!toggle)
            return false;
        this._toggle = toggle;
        this._portal = toggle._proxy;
        const extension = this;
        const both = {
            get BackgroundApps() {
                return [...extension._portal?.BackgroundApps ?? [], ...extension._apps];
            },
        };
        Object.defineProperty(toggle, '_proxy', {
            configurable: true,
            get: () => both,
            set: portal => (this._portal = portal),
        });
        const sync = toggle._sync;
        toggle._sync = () => {
            sync.call(toggle);
            const ours = new Set(this._apps.map(({app_id: id}) => id.unpack()));
            for (const item of toggle._appsSection._getMenuItems()) {
                const id = item.app.get_id().replace(/\.desktop$/, '');
                // GNOME would run "flatpak kill".
                if (ours.has(id))
                    item._quitApp = () => this._quit(id, item);
            }
        };
        return true;
    }

    async _quit(id, item) {
        const pid = findRunning().get(id);
        if (!pid) {
            this._refresh();
            return;
        }
        Gio.Subprocess.new(APPS[id].quit ?? ['kill', `${pid}`], Gio.SubprocessFlags.NONE);
        item._spinner.play();
        let checks = QUIT_CHECKS;
        const timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, QUIT_CHECK_MS, () => {
            if (GLib.file_test(`/proc/${pid}`, GLib.FileTest.EXISTS) && --checks > 0)
                return GLib.SOURCE_CONTINUE;
            this._timers.delete(timer);
            this._refresh();
            return GLib.SOURCE_REMOVE;
        });
        this._timers.add(timer);
    }
}
