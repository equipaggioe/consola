// Run with `node --test index.test.mjs`; `tests/test_camera.py` runs it under pytest.

import assert from 'node:assert/strict';
import { existsSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';
import { test } from 'node:test';

import { callServer, checkSupported, combinations, parseArgs, resetServer, shotPath, signInApp, signInWeb } from './index.mjs';

const supported = {
	panel: { themes: ['dark'], languages: ['es'] },
	app: { themes: ['dark', 'light'], languages: ['es', 'en'], mobile: true }
};
const argv = (extra = []) => ['--apps', 'panel', '--themes', 'dark', '--languages', 'es', '--output', '/raw', '--kit', '/k.mjs', ...extra];

test('lee el contrato', () => {
	const args = parseArgs(argv(), supported);
	assert.deepEqual(args, { apps: ['panel'], themes: ['dark'], languages: ['es'], output: '/raw', kit: '/k.mjs', device: '' });
	const movil = parseArgs(['--apps', 'app', '--themes', 'dark,light', '--languages', 'es,en', '--output', '/raw', '--kit', '/k', '--device', 'emulator-5554'], supported);
	assert.deepEqual(combinations(movil), [
		{ theme: 'dark', language: 'es' },
		{ theme: 'dark', language: 'en' },
		{ theme: 'light', language: 'es' },
		{ theme: 'light', language: 'en' }
	]);
});

test('lo que la cámara no soporta es error, no se salta', () => {
	assert.throws(() => parseArgs(['--apps', 'panel', '--themes', 'light', '--languages', 'es', '--output', '/r', '--kit', '/k'], supported), /panel: no tiene el tema light/);
	assert.throws(() => parseArgs(['--apps', 'panel', '--themes', 'dark', '--languages', 'en', '--output', '/r', '--kit', '/k'], supported), /panel: no tiene el idioma en/);
	assert.throws(() => parseArgs(['--apps', 'landing', '--themes', 'dark', '--languages', 'es', '--output', '/r', '--kit', '/k'], supported), /landing: esta cámara no la captura/);
	assert.throws(() => parseArgs(['--apps', 'app', '--themes', 'dark', '--languages', 'es', '--output', '/r', '--kit', '/k'], supported), /falta --device/);
	assert.throws(() => parseArgs(argv(['--pantalla', 'chat']), supported), /Argumento desconocido: --pantalla/);
	assert.throws(() => parseArgs(['--apps', 'panel', '--themes', 'dark', '--languages', 'es', '--kit', '/k'], supported), /Falta --output/);
});

test('con --supported imprime lo que captura y termina (ADR-0054)', () => {
	const kit = pathToFileURL(join(import.meta.dirname, 'index.mjs')).href;
	const camera = `const kit = await import(${JSON.stringify(kit)});
		kit.parseArgs(process.argv.slice(1), ${JSON.stringify(supported)});
		console.log('no debería llegar aquí');`;
	const out = execFileSync(process.execPath, ['--input-type=module', '-e', camera, '--', '--supported', '--kit', '/k.mjs'], { encoding: 'utf8' });
	assert.deepEqual(JSON.parse(out), supported);
});

test('lo que declara la cámara se revisa antes de usarlo', () => {
	assert.equal(checkSupported(supported), supported);
	assert.throws(() => checkSupported({}), /no declara ninguna app/);
	assert.throws(() => checkSupported({ panel: { themes: ['sepia'], languages: ['es'] } }), /panel: sepia no es un tema del contrato/);
	assert.throws(() => checkSupported({ panel: { themes: ['dark'], languages: [] } }), /panel: falta languages/);
	assert.throws(() => checkSupported({ panel: { themes: ['dark'], languages: ['es'], movil: true } }), /clave desconocida movil/);
	assert.throws(() => parseArgs(argv(), { panel: { themes: ['dark'] } }), /panel: falta languages/);
});

test('el nombre del crudo es el del contrato', () => {
	const output = mkdtempSync(join(tmpdir(), 'camara-'));
	const path = shotPath(output, 'panel', 'chat', 'dark', 'es');
	assert.equal(path, join(output, 'panel', 'chat.dark.es.png'));
	assert.ok(existsSync(join(output, 'panel')));
	assert.throws(() => shotPath(output, 'panel', 'chat.v2', 'dark', 'es'), /Nombre de pantalla/);
});

/** Runs `fn` with a `fetch` that answers `answer(url, options)`, and returns what was asked. */
const asked = async (answer, fn) => {
	const real = globalThis.fetch;
	const seen = [];
	globalThis.fetch = async (url, options) => {
		seen.push([options.method, url, options.body, options.headers]);
		return answer();
	};
	try {
		await fn();
	} finally {
		globalThis.fetch = real;
	}
	return seen;
};

test('el servidor de ejemplo vuelve a empezar, y da la sesión del superadministrador', async () => {
	const seen = await asked(
		() => Response.json({ cookie: 'abc' }),
		async () => assert.deepEqual(await resetServer(), { cookie: 'abc' })
	);
	assert.deepEqual(seen.map(([method, url]) => [method, url]), [['POST', 'http://localhost:8001/reset']]);
});

test('sin el servidor de ejemplo, o si no vuelve a empezar, la corrida falla', async () => {
	await asked(
		() => Response.json({ detail: 'sin base' }, { status: 500 }),
		() => assert.rejects(resetServer(), /no volvió a empezar: sin base/)
	);
	await asked(
		() => {
			throw new TypeError('fetch failed');
		},
		() => assert.rejects(resetServer(), /no está levantado en http:\/\/localhost:8000/)
	);
});

test('llama al servidor como un cliente, y lo que no es 2xx es error', async () => {
	const seen = await asked(
		() => Response.json({ id: 1 }),
		async () => assert.deepEqual(await callServer('POST', '/api/rooms', { body: { a: 1 }, headers: { Authorization: 'x' } }), { id: 1 })
	);
	assert.deepEqual(seen, [
		['POST', 'http://localhost:8000/api/rooms', '{"a":1}', { 'Content-Type': 'application/json', Authorization: 'x' }]
	]);
	await asked(
		() => new Response(null, { status: 204 }),
		async () => assert.equal(await callServer('POST', '/api/out'), '')
	);
	await asked(
		() => new Response('no', { status: 403 }),
		() => assert.rejects(callServer('GET', '/api/rooms'), /GET \/api\/rooms contestó 403: no/)
	);
});

test('entra con un teléfono de revisión, en la app y en la web', async () => {
	const phone = '+526641234567';
	const app = await asked(
		() => Response.json({ access_token: 'a' }),
		async () => assert.equal(await signInApp(phone), 'a')
	);
	assert.deepEqual(app.map(([method, url, body]) => [method, url, JSON.parse(body)]), [
		['POST', 'http://localhost:8000/api/auth/sms/code', { phone }],
		['POST', 'http://localhost:8000/api/auth/sms/token', { phone, code: '123456' }]
	]);
	await asked(
		() => new Response(null, { status: 204, headers: { 'Set-Cookie': '__Host-session=abc; Path=/; Secure' } }),
		async () => assert.equal(await signInWeb(phone), 'abc')
	);
	await asked(
		() => Response.json({}),
		() => assert.rejects(signInWeb(phone), /no abrió la sesión de \+526641234567/)
	);
});
