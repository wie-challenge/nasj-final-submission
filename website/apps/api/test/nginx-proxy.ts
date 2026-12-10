import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:net';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';

const exec = promisify(execFile);

async function freePort(): Promise<number> {
  const server = createServer();
  let port = 0;
  await new Promise<void>((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      port = (server.address() as { port: number }).port;
      server.close(() => resolve());
    });
  });
  return port;
}

export async function startNginxProxy(apiPort: number) {
  const port = await freePort();
  const directory = await mkdtemp(join(tmpdir(), 'nasj-nginx-'));
  const config = join(directory, 'default.conf');
  await writeFile(
    config,
    `server {\n` +
      `  listen 127.0.0.1:${port};\n` +
      `  location /api/ {\n` +
      `    proxy_set_header Host $host;\n` +
      `    proxy_set_header X-Real-IP $remote_addr;\n` +
      `    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;\n` +
      `    proxy_set_header X-Forwarded-Proto $scheme;\n` +
      `    proxy_pass http://127.0.0.1:${apiPort};\n` +
      `  }\n` +
      `  location / { return 404; }\n` +
      `}\n`,
  );

  let container = '';
  try {
    ({ stdout: container } = await exec('docker', [
      'run',
      '-d',
      '--rm',
      '--network',
      'host',
      '-v',
      `${config}:/etc/nginx/conf.d/default.conf:ro`,
      'nginx:1.24.0-alpine',
    ]));
    const baseUrl = `http://127.0.0.1:${port}`;
    let ready = false;
    for (let attempt = 0; attempt < 60; attempt++) {
      try {
        const response = await fetch(`${baseUrl}/not-api`, { signal: AbortSignal.timeout(500) });
        if (response.status === 404) {
          ready = true;
          break;
        }
      } catch {}
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    if (!ready) throw new Error('Disposable Nginx proxy did not become ready.');
    return {
      baseUrl,
      async stop() {
        await exec('docker', ['rm', '-f', container.trim()]);
        await rm(directory, { recursive: true, force: true });
      },
    };
  } catch (error) {
    if (container.trim()) await exec('docker', ['rm', '-f', container.trim()]).catch(() => {});
    await rm(directory, { recursive: true, force: true });
    throw error;
  }
}
