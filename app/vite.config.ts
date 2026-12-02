import fs from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import type { Plugin, ResolvedConfig } from 'vite';
import { defineConfig } from 'vitest/config';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const ALLOWED_LEVELS = new Set(['a2', 'b1', 'b2', 'c1']);
const SAFE_MP3_RE = /^[a-z0-9][a-z0-9_-]*\.mp3$/;
const AUDIO_PREFIX_RE = /^\/+(?:(?:\.|%2e)\/+)*audio(?:$|\/|\\|%2f|%5c)/i;
const AUDIO_URL_RE = /^\/audio\/(a2|b1|b2|c1)\/([a-z0-9][a-z0-9_-]*\.mp3)$/;
const FORBIDDEN_RAW_RE = /\0|%00|\\|%5c|%2e|%2f|\.\./i;
const RANGE_HEADER_RE = /^bytes=(\d*)-(\d*)$/;

interface ManifestShape {
  allowed_audio?: Record<string, unknown>;
}

/**
 * Hardened Practice-Audio Security Bridge for Engels op Niveau.
 *
 * Enforces an authoritative whitelist loaded from
 * `app/src/data/generated/self_study_manifest.json` so ONLY student-safe
 * practice MP3s are served in dev/preview or copied into `app/dist/audio/`.
 * All confidential exam/dictation/placement tracks and traversal probes
 * strictly return HTTP 404 (never falling through to Vite's SPA index.html).
 */
function practiceAudioSecurityBridge(): Plugin {
  const manifestPath = path.resolve(__dirname, 'src/data/generated/self_study_manifest.json');
  const devAudioSourceDir = path.resolve(__dirname, '../dist/audio');

  let resolvedConfig: ResolvedConfig | null = null;
  let cachedMtimeMs = -1;
  let cachedWhitelist = new Map<string, Set<string>>();

  function loadWhitelist(): Map<string, Set<string>> {
    let stat: fs.Stats;
    try {
      stat = fs.statSync(manifestPath);
    } catch {
      cachedMtimeMs = -1;
      cachedWhitelist = new Map();
      return cachedWhitelist;
    }

    if (stat.mtimeMs === cachedMtimeMs) {
      return cachedWhitelist;
    }

    const nextWhitelist = new Map<string, Set<string>>();
    try {
      const raw = fs.readFileSync(manifestPath, 'utf-8');
      const parsed = JSON.parse(raw) as ManifestShape;
      const allowedAudio = parsed.allowed_audio;
      if (allowedAudio && typeof allowedAudio === 'object') {
        for (const [level, files] of Object.entries(allowedAudio)) {
          if (!ALLOWED_LEVELS.has(level) || !Array.isArray(files)) {
            continue;
          }
          const validFiles = new Set<string>();
          for (const entry of files) {
            if (typeof entry === 'string' && SAFE_MP3_RE.test(entry)) {
              validFiles.add(entry);
            }
          }
          if (validFiles.size > 0) {
            nextWhitelist.set(level, validFiles);
          }
        }
      }
      cachedMtimeMs = stat.mtimeMs;
      cachedWhitelist = nextWhitelist;
    } catch {
      cachedMtimeMs = -1;
      cachedWhitelist = new Map();
    }

    return cachedWhitelist;
  }

  function sendTextResponse(
    res: ServerResponse,
    statusCode: number,
    body: string,
    extraHeaders?: Record<string, string>,
  ): void {
    res.statusCode = statusCode;
    res.setHeader('Content-Type', 'text/plain; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    if (extraHeaders) {
      for (const [key, value] of Object.entries(extraHeaders)) {
        res.setHeader(key, value);
      }
    }
    res.end(body);
  }

  function sendNotFound(res: ServerResponse): void {
    sendTextResponse(res, 404, 'Not Found');
  }

  function stripConfiguredBase(rawPath: string): string {
    const base = resolvedConfig?.base ?? '/';
    if (!base || base === '/' || !base.startsWith('/')) {
      return rawPath;
    }
    const normalizedBase = base.endsWith('/') ? base.slice(0, -1) : base;
    if (rawPath === normalizedBase || rawPath.startsWith(`${normalizedBase}/`)) {
      return rawPath.slice(normalizedBase.length) || '/';
    }
    return rawPath;
  }

  function resolveSafeAudioFile(audioRootDir: string, level: string, filename: string): string | null {
    let realAudioRoot: string;
    try {
      realAudioRoot = fs.realpathSync(audioRootDir);
    } catch {
      return null;
    }

    const levelDirPath = path.join(realAudioRoot, level);
    try {
      const levelDirStat = fs.lstatSync(levelDirPath);
      if (!levelDirStat.isDirectory() || levelDirStat.isSymbolicLink()) {
        return null;
      }
    } catch {
      return null;
    }

    const candidatePath = path.join(levelDirPath, filename);
    try {
      const fileStat = fs.lstatSync(candidatePath);
      if (!fileStat.isFile() || fileStat.isSymbolicLink()) {
        return null;
      }
    } catch {
      return null;
    }

    let realTarget: string;
    try {
      realTarget = fs.realpathSync(candidatePath);
    } catch {
      return null;
    }

    const expectedPath = path.join(realAudioRoot, level, filename);
    if (realTarget !== expectedPath || !realTarget.startsWith(realAudioRoot + path.sep)) {
      return null;
    }

    return realTarget;
  }

  function createAudioMiddleware(audioRootDir: string, isDev: boolean) {
    return (req: IncomingMessage, res: ServerResponse, next: () => void): void => {
      const rawUrl = req.url ?? '';
      const rawPathWithBase = rawUrl.split('?')[0] ?? '';
      const rawPath = stripConfiguredBase(rawPathWithBase);

      // Step A: Intercept /audio, /audio/*, and malformed leading-prefix variants
      // (e.g. //audio/..., /./audio/..., /audio\...) terminally — NEVER call next().
      if (!AUDIO_PREFIX_RE.test(rawPath)) {
        next();
        return;
      }

      // Step B: Method check
      const method = (req.method ?? 'GET').toUpperCase();
      if (method !== 'GET' && method !== 'HEAD') {
        sendTextResponse(res, 405, 'Method Not Allowed', { Allow: 'GET, HEAD' });
        return;
      }

      // Step C: Raw encoding, null-byte & traversal rejection
      if (FORBIDDEN_RAW_RE.test(rawUrl)) {
        sendNotFound(res);
        return;
      }

      let decodedPath: string;
      try {
        decodedPath = decodeURIComponent(rawPath);
      } catch {
        sendNotFound(res);
        return;
      }

      if (decodedPath !== rawPath) {
        sendNotFound(res);
        return;
      }

      const match = AUDIO_URL_RE.exec(decodedPath);
      if (!match) {
        sendNotFound(res);
        return;
      }

      const level = match[1];
      const filename = match[2];

      // Step D: Authoritative whitelist enforcement
      const whitelist = loadWhitelist();
      if (!ALLOWED_LEVELS.has(level) || !SAFE_MP3_RE.test(filename) || !whitelist.get(level)?.has(filename)) {
        sendNotFound(res);
        return;
      }

      // Step E: Filesystem & symlink containment check
      const realTarget = resolveSafeAudioFile(audioRootDir, level, filename);
      if (!realTarget) {
        sendNotFound(res);
        return;
      }

      let fileSize: number;
      try {
        fileSize = fs.statSync(realTarget).size;
      } catch {
        sendNotFound(res);
        return;
      }

      // RFC 9110 Range streaming with audio/mpeg MIME type
      res.setHeader('Content-Type', 'audio/mpeg');
      res.setHeader('Accept-Ranges', 'bytes');
      res.setHeader('X-Content-Type-Options', 'nosniff');
      res.setHeader('Cache-Control', isDev ? 'no-cache' : 'public, max-age=3600');

      const rawRangeHeader = req.headers.range;
      const rangeHeader = Array.isArray(rawRangeHeader) ? rawRangeHeader[0] : rawRangeHeader;

      if (!rangeHeader) {
        res.statusCode = 200;
        res.setHeader('Content-Length', String(fileSize));
        if (method === 'HEAD') {
          res.end();
          return;
        }
        const stream = fs.createReadStream(realTarget);
        stream.on('error', () => {
          if (!res.headersSent) {
            sendNotFound(res);
          } else {
            res.destroy();
          }
        });
        res.on('close', () => {
          stream.destroy();
        });
        stream.pipe(res);
        return;
      }

      const rangeMatch = RANGE_HEADER_RE.exec(rangeHeader.trim());
      if (!rangeMatch) {
        sendTextResponse(res, 416, 'Range Not Satisfiable', {
          'Content-Range': `bytes */${fileSize}`,
        });
        return;
      }

      const startStr = rangeMatch[1];
      const endStr = rangeMatch[2];
      if (!startStr && !endStr) {
        sendTextResponse(res, 416, 'Range Not Satisfiable', {
          'Content-Range': `bytes */${fileSize}`,
        });
        return;
      }

      let start: number;
      let end: number;

      if (!startStr && endStr) {
        // Suffix byte range: bytes=-N
        const suffixLength = Number.parseInt(endStr, 10);
        if (!Number.isFinite(suffixLength) || suffixLength <= 0 || fileSize === 0) {
          sendTextResponse(res, 416, 'Range Not Satisfiable', {
            'Content-Range': `bytes */${fileSize}`,
          });
          return;
        }
        start = Math.max(fileSize - suffixLength, 0);
        end = fileSize - 1;
      } else if (startStr && !endStr) {
        // Open-ended byte range: bytes=S-
        start = Number.parseInt(startStr, 10);
        end = fileSize - 1;
      } else {
        // Bounded byte range: bytes=S-E
        start = Number.parseInt(startStr, 10);
        end = Math.min(Number.parseInt(endStr, 10), fileSize - 1);
      }

      if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || start > end || start >= fileSize) {
        sendTextResponse(res, 416, 'Range Not Satisfiable', {
          'Content-Range': `bytes */${fileSize}`,
        });
        return;
      }

      const chunkSize = end - start + 1;
      res.statusCode = 206;
      res.setHeader('Content-Range', `bytes ${start}-${end}/${fileSize}`);
      res.setHeader('Content-Length', String(chunkSize));

      if (method === 'HEAD') {
        res.end();
        return;
      }

      const stream = fs.createReadStream(realTarget, { start, end });
      stream.on('error', () => {
        if (!res.headersSent) {
          sendNotFound(res);
        } else {
          res.destroy();
        }
      });
      res.on('close', () => {
        stream.destroy();
      });
      stream.pipe(res);
    };
  }

  return {
    name: 'practice-audio-security-bridge',
    configResolved(config) {
      resolvedConfig = config;
    },
    configureServer(server) {
      server.middlewares.use(createAudioMiddleware(devAudioSourceDir, true));
    },
    configurePreviewServer(server) {
      const outDir = path.resolve(
        resolvedConfig?.root ?? __dirname,
        resolvedConfig?.build.outDir ?? 'dist',
      );
      server.middlewares.use(createAudioMiddleware(path.join(outDir, 'audio'), false));
    },
    closeBundle() {
      if (resolvedConfig?.command !== 'build') {
        return;
      }

      const outDir = path.resolve(
        resolvedConfig.root,
        resolvedConfig.build.outDir,
      );
      const destAudioRoot = path.join(outDir, 'audio');
      fs.rmSync(destAudioRoot, { recursive: true, force: true });

      const whitelist = loadWhitelist();
      if (whitelist.size === 0) {
        return;
      }

      if (!fs.existsSync(devAudioSourceDir)) {
        console.warn(`[practice-audio-security-bridge] Source audio directory not found: ${devAudioSourceDir}`);
        return;
      }

      let copiedCount = 0;
      for (const [level, filenames] of whitelist.entries()) {
        if (!ALLOWED_LEVELS.has(level)) {
          continue;
        }
        for (const filename of filenames) {
          if (!SAFE_MP3_RE.test(filename)) {
            continue;
          }
          const realSrcFile = resolveSafeAudioFile(devAudioSourceDir, level, filename);
          if (!realSrcFile) {
            console.warn(
              `[practice-audio-security-bridge] Whitelisted practice audio missing or rejected: ${level}/${filename}`,
            );
            continue;
          }
          const destLevelDir = path.join(destAudioRoot, level);
          fs.mkdirSync(destLevelDir, { recursive: true });
          fs.copyFileSync(realSrcFile, path.join(destLevelDir, filename));
          copiedCount += 1;
        }
      }

      console.info(`[practice-audio-security-bridge] Copied ${copiedCount} whitelisted practice MP3 file(s) to ${destAudioRoot}`);
    },
  };
}

const testSetupPath = path.resolve(__dirname, 'src/__tests__/setup.ts');

export default defineConfig({
  base: process.env.VITE_BASE_PATH || '/',
  plugins: [react(), tailwindcss(), practiceAudioSecurityBridge()],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: fs.existsSync(testSetupPath) ? ['./src/__tests__/setup.ts'] : [],
  },
});
