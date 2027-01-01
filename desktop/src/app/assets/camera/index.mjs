// Camera kit: the plumbing every repo camera shares (ADR-0051).
//
// A repo camera imports this file from the path Consola passes in `--kit`:
//
//   const kitPath = process.argv[process.argv.indexOf('--kit') + 1];
//   const kit = await import(pathToFileURL(kitPath).href);
//
// It has no dependencies of its own: it lives outside the repo, so it cannot
// resolve the repo's `node_modules`. Whatever needs Playwright receives the
// browser from the camera.
//
// The clients talk to the server of the repo over its example data
// (`mock_data/`), which Consola runs beside the camera and deletes at the end
// (ADR-0170): `server.py` of canone. By hand it is started first.

import { execFileSync, spawn } from 'node:child_process';
import { mkdirSync, writeSync } from 'node:fs';
import { join } from 'node:path';

// --- Contract with Consola (ADR-0049) -----------------------------------------

/** The contract's themes, as the browser's `prefers-color-scheme` names them. */
export const COLOR_SCHEMES = { light: 'light', dark: 'dark' };

const LIST_FLAGS = ['apps', 'themes', 'languages'];
const VALUE_FLAGS = ['output', 'device', 'kit'];

/**
 * Checks what a camera declares it can shoot. A mistake in it is the camera's
 * error, found before Consola offers anything from it.
 */
export const checkSupported = (supported) => {
	const problems = [];
	const apps = Object.entries(supported ?? {});
	if (apps.length === 0) problems.push('no declara ninguna app');
	for (const [app, spec] of apps) {
		const { themes, languages, mobile, ...rest } = spec ?? {};
		if (!Array.isArray(themes) || themes.length === 0) problems.push(`${app}: falta themes`);
		else for (const theme of themes.filter((t) => !(t in COLOR_SCHEMES))) problems.push(`${app}: ${theme} no es un tema del contrato`);
		if (!Array.isArray(languages) || languages.length === 0) problems.push(`${app}: falta languages`);
		if (mobile !== undefined && typeof mobile !== 'boolean') problems.push(`${app}: mobile tiene que ser true o false`);
		for (const key of Object.keys(rest)) problems.push(`${app}: clave desconocida ${key}`);
	}
	if (problems.length) throw new Error(`Lo que declara la cámara no es válido:\n  ${problems.join('\n  ')}`);
	return supported;
};

/**
 * Reads the arguments Consola passes and checks them against what the camera
 * can take.
 *
 * `supported` maps each app to the themes and languages it can be shot in, and
 * `mobile: true` for the ones that need `--device`:
 *
 *   { panel: { themes: ['dark'], languages: ['es'] },
 *     app: { themes: ['dark'], languages: ['es'], mobile: true } }
 *
 * Anything asked for that is not supported is an error, never skipped.
 *
 * With `--supported`, Consola is asking what to offer (ADR-0054): the camera
 * prints `supported` as JSON and exits here, before starting anything. That is
 * why a camera calls this first.
 */
export const parseArgs = (argv, supported) => {
	checkSupported(supported);
	if (argv.includes('--supported')) {
		// Synchronous: an exit right after an asynchronous write can cut a pipe short.
		writeSync(1, `${JSON.stringify(supported)}\n`);
		process.exit(0);
	}
	const args = { device: '' };
	for (let i = 0; i < argv.length; i += 2) {
		const flag = argv[i].replace(/^--/, '');
		const value = argv[i + 1];
		if (!argv[i].startsWith('--') || ![...LIST_FLAGS, ...VALUE_FLAGS].includes(flag)) {
			throw new Error(`Argumento desconocido: ${argv[i]}`);
		}
		if (value === undefined || value.startsWith('--')) throw new Error(`Falta el valor de --${flag}.`);
		args[flag] = LIST_FLAGS.includes(flag) ? value.split(',').filter(Boolean) : value;
	}
	for (const flag of [...LIST_FLAGS, 'output', 'kit']) {
		if (!args[flag] || args[flag].length === 0) throw new Error(`Falta --${flag}.`);
	}

	const problems = [];
	for (const app of args.apps) {
		const spec = supported[app];
		if (!spec) {
			problems.push(`${app}: esta cámara no la captura (sabe: ${Object.keys(supported).join(', ')})`);
			continue;
		}
		for (const theme of args.themes) {
			if (!(theme in COLOR_SCHEMES)) problems.push(`${theme}: no es un tema del contrato`);
			else if (!spec.themes.includes(theme)) problems.push(`${app}: no tiene el tema ${theme}`);
		}
		for (const language of args.languages) {
			if (!spec.languages.includes(language)) problems.push(`${app}: no tiene el idioma ${language}`);
		}
		if (spec.mobile && !args.device) problems.push(`${app}: es una app móvil y falta --device`);
	}
	if (problems.length) throw new Error(`No se puede capturar lo pedido:\n  ${[...new Set(problems)].join('\n  ')}`);
	return args;
};

/** Every theme × language pair asked for, in a stable order. */
export const combinations = (args) =>
	args.themes.flatMap((theme) => args.languages.map((language) => ({ theme, language })));

/** Where a raw shot goes: `<output>/<app>/<screen>.<theme>.<language>.png`. */
export const shotPath = (output, app, screen, theme, language) => {
	if (/[.\\/]/.test(screen)) throw new Error(`Nombre de pantalla inválido: "${screen}" (sin puntos ni barras).`);
	const dir = join(output, app);
	mkdirSync(dir, { recursive: true });
	return join(dir, `${screen}.${theme}.${language}.png`);
};

/** Runs the camera and turns any error into a message and a non-zero exit. */
export const main = async (camera) => {
	try {
		await camera();
	} catch (error) {
		console.error(error instanceof Error ? error.message : String(error));
		if (process.env.CAMARA_STACK) console.error(error);
		process.exit(1);
	}
};

// --- Processes ----------------------------------------------------------------

/** Resolves when the process exits with 0; rejects with its name otherwise. */
const waitForExit = (child, name) =>
	new Promise((resolve, reject) => {
		child.on('exit', (code) => (code === 0 ? resolve() : reject(new Error(`${name} terminó con código ${code}.`))));
		child.on('error', reject);
	});

/** Polls `url` until it answers 2xx, or fails after `seconds`. */
const waitForUrl = async (url, seconds = 60) => {
	for (let i = 0; i < seconds * 2; i++) {
		try {
			if ((await fetch(url)).ok) return;
		} catch {
			// Not up yet.
		}
		await new Promise((r) => setTimeout(r, 500));
	}
	throw new Error(`No respondió ${url} en ${seconds} s.`);
};

// --- The server of the example data (ADR-0170) ------------------------------------

/** Where it serves: the port the Vite of a repo of canone proxies `/api` to. */
export const SERVER = 'http://localhost:8000';
/** Where it is asked to start again. */
export const CONTROL = 'http://localhost:8001';

/**
 * Starts the server again over its example data, just written, and returns
 * `{ cookie }`: the web session of a superadmin. Call it before each theme and
 * language: what a run changes, or what expires, does not reach the next one.
 */
export const resetServer = async () => {
	let answer;
	try {
		answer = await fetch(`${CONTROL}/reset`, { method: 'POST' });
	} catch (error) {
		throw new Error(`El servidor de ejemplo no está levantado en ${SERVER}.`, { cause: error });
	}
	const body = await answer.json();
	if (!answer.ok) throw new Error(`El servidor de ejemplo no volvió a empezar: ${body.detail}`);
	return body;
};

/**
 * Calls the server as a client does and returns the JSON of its answer, or its
 * text if it is not JSON. An answer that is not 2xx is an error.
 */
export const callServer = async (method, path, { body, headers = {} } = {}) => {
	const answer = await fetch(`${SERVER}${path}`, {
		method,
		headers: { ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...headers },
		body: body === undefined ? undefined : JSON.stringify(body)
	});
	const text = await answer.text();
	if (!answer.ok) throw new Error(`${method} ${path} contestó ${answer.status}: ${text}`);
	return (answer.headers.get('content-type') ?? '').includes('json') ? JSON.parse(text) : text;
};

/** The code of every phone of `review_codes` of `server/sample.json`. */
export const REVIEW_CODE = '123456';

const askCode = (phone) => callServer('POST', '/api/auth/sms/code', { body: { phone } });

/** Signs an app in with a phone of `review_codes`, and returns its access token. */
export const signInApp = async (phone) => {
	await askCode(phone);
	const tokens = await callServer('POST', '/api/auth/sms/token', { body: { phone, code: REVIEW_CODE } });
	return tokens.access_token;
};

/** Signs a web in with a phone of `review_codes`, and returns its cookie, for `useSession`. */
export const signInWeb = async (phone) => {
	await askCode(phone);
	const answer = await fetch(`${SERVER}/api/auth/sms/cookie`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ phone, code: REVIEW_CODE })
	});
	const cookie = answer.headers.getSetCookie().find((line) => line.startsWith('__Host-session='));
	if (!cookie) throw new Error(`El servidor de ejemplo no abrió la sesión de ${phone}: ${answer.status} ${await answer.text()}`);
	return cookie.slice(cookie.indexOf('=') + 1, cookie.indexOf(';'));
};

/** Opens a web session in a page, with the cookie of canone. */
export const useSession = (page, cookie) =>
	// The cookie is Secure and __Host-: Chromium takes it for an https URL, and
	// sends it to localhost also over http.
	page.context().addCookies([
		{ name: '__Host-session', value: cookie, url: 'https://localhost', secure: true, httpOnly: true, sameSite: 'Strict' }
	]);

// --- Web ------------------------------------------------------------------------

/**
 * Starts the repo's Vite dev server for one app and waits for `readyPath`.
 *
 * Vite runs with this same Node and without `npx` or a shell, so `stop()`
 * reaches it and not a middleman that leaves it holding the port. It does not
 * inherit `VSCODE_CWD`: with it, UnoCSS's icon preset believes it runs inside
 * the editor and loads no local collection.
 */
export const startVite = async ({ appDir, port, env = {}, readyPath = '/' }) => {
	const { VSCODE_CWD: _, ...inherited } = process.env;
	const vite = spawn(
		process.execPath,
		[join(appDir, 'node_modules', 'vite', 'bin', 'vite.js'), 'dev', '--port', String(port), '--strictPort'],
		{ cwd: appDir, env: { ...inherited, ...env }, stdio: 'ignore' }
	);
	const origin = `http://localhost:${port}`;
	try {
		await waitForUrl(origin + readyPath, 60);
	} catch (error) {
		vite.kill();
		throw error;
	}
	return { origin, stop: () => vite.kill() };
};

/**
 * A page for one theme and language: color scheme, locale, time zone and a
 * clock that starts at `now` and runs from there.
 */
export const openPage = async (browser, { theme, language, timezoneId, now, viewport, deviceScaleFactor = 2 }) => {
	const context = await browser.newContext({
		viewport,
		deviceScaleFactor,
		colorScheme: COLOR_SCHEMES[theme],
		locale: language,
		timezoneId
	});
	// The server names itself by its public address, over https, which here
	// nobody answers: what it links to, as the style of the map, comes through
	// Vite like the rest of `/api`.
	await context.route('**/api/config', async (route) => {
		const answer = await route.fetch();
		const body = await answer.text();
		const { origin } = new URL(route.request().url());
		await route.fulfill({ response: answer, body: body.replaceAll(SERVER.replace('http:', 'https:'), origin) });
	});
	const page = await context.newPage();
	if (now) await page.clock.install({ time: now });
	page.on('pageerror', (error) => console.warn(`  [página] ${error.message}`));
	return page;
};

const isReload = (error) => /context was destroyed|navigat/i.test(String(error));

/**
 * Runs `fn(page)` again if the page reloaded under it. Cold, Vite optimizes
 * dependencies and reloads the page mid-load.
 */
export const retryOnReload = async (page, fn, attempts = 3) => {
	for (let attempt = 1; ; attempt++) {
		await page.waitForLoadState('networkidle');
		try {
			return await fn(page);
		} catch (error) {
			if (attempt >= attempts || !isReload(error)) throw error;
		}
	}
};

/**
 * Goes to `url` and waits for `ready(page)`. If it does not come, loads the
 * page once more: a cold Vite can reload it mid-load and leave it empty.
 */
export const visit = async (page, url, ready, attempts = 2) => {
	for (let attempt = 1; ; attempt++) {
		await page.goto(url);
		try {
			await ready(page);
			return;
		} catch (error) {
			if (attempt >= attempts) throw error;
		}
	}
};

/** Leaves the page `settleMs` (fonts, local data, map tiles) and saves it. */
export const shoot = async (page, path, settleMs = 4000) => {
	await page.waitForTimeout(settleMs);
	await page.screenshot({ path });
	console.log(`  ${path}`);
};

// --- Android --------------------------------------------------------------------

const pad = (n) => String(n).padStart(2, '0');

/**
 * `adb` on one device. The clock needs root (`adb root`), which emulators
 * without Play Store grant.
 */
export const android = (device) => {
	const adb = (...args) => execFileSync('adb', ['-s', device, ...args], { encoding: 'utf8' });
	return {
		adb,
		setTimezone: (timezone) => adb('shell', 'service', 'call', 'alarm', '3', 's16', timezone),
		root() {
			adb('root');
			adb('wait-for-device');
		},
		/** The device reaches a port of this PC at its own localhost, an emulator or a phone alike. */
		reach(port) {
			adb('reverse', `tcp:${port}`, `tcp:${port}`);
		},
		/**
		 * Stops automatic time and sets the clock. Call it once the app is up:
		 * a jump before confuses `flutter drive`, which looks for the VM port in
		 * logcat by time.
		 */
		setClock(at) {
			adb('shell', 'settings', 'put', 'global', 'auto_time', '0');
			adb('shell', 'date', `${pad(at.getMonth() + 1)}${pad(at.getDate())}${pad(at.getHours())}${pad(at.getMinutes())}${at.getFullYear()}.00`);
		},
		restoreClock: () => adb('shell', 'settings', 'put', 'global', 'auto_time', '1')
	};
};

/**
 * Runs an integration test with `flutter drive` for one theme and language.
 *
 * The test gets `SHOTS_THEME` and `SHOTS_LANGUAGE` as `--dart-define`, and
 * where the server is: `API_BASE_URL`, and `SHOTS_CONTROL`, where it asks for
 * the example data again once it is up. Building and installing take longer
 * than what expires in it. The
 * host-side driver gets `SHOTS_DIR` and `SHOTS_SUFFIX` in its environment and
 * saves each screenshot as `<SHOTS_DIR>/<name>.<SHOTS_SUFFIX>.png`, which is
 * the contract's name.
 */
export const flutterDrive = ({ appDir, device, driver, target, output, app, theme, language, defines = {} }) => {
	const dir = join(output, app);
	mkdirSync(dir, { recursive: true });
	for (const url of [SERVER, CONTROL]) android(device).reach(new URL(url).port);
	const allDefines = {
		API_BASE_URL: SERVER,
		SHOTS_CONTROL: CONTROL,
		...defines,
		SHOTS_THEME: theme,
		SHOTS_LANGUAGE: language
	};
	return waitForExit(
		spawn(
			'flutter',
			[
				'drive',
				...(process.env.CAMARA_VERBOSE ? ['-v'] : []),
				`--driver=${driver}`,
				`--target=${target}`,
				'-d',
				device,
				...Object.entries(allDefines).map(([k, v]) => `--dart-define=${k}=${v}`)
			],
			{
				cwd: appDir,
				stdio: 'inherit',
				shell: process.platform === 'win32',
				env: { ...process.env, SHOTS_DIR: dir, SHOTS_SUFFIX: `${theme}.${language}` }
			}
		),
		'flutter drive'
	);
};
