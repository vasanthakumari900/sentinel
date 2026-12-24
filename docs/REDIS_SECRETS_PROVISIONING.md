# Redis Secret-File Provisioning & Production Hardening (`F-06`)

**Status:** **Implemented and live-verified** in [`docker-compose.yml`](../docker-compose.yml) (stdin config delivery, `read_only: true`, `tmpfs /tmp`, `appendonly yes`, `dir /data`, `cap_drop: [ALL]`, `no-new-privileges:true`, credential-free `REDIS_URL` + `REDIS_PASSWORD_FILE`). Native Linux production secret-file permission enforcement (`0400`/`0440` or Swarm/Kubernetes Secrets) remains required on the target production host.

## Goal
Eliminate `REDIS_PASSWORD` from:
- `redis-server` process arguments (`/proc/cmdline` / `ps aux`)
- Persistent config files inside the container filesystem (no `/tmp/redis.conf`)
- Docker Compose `command:` metadata (`docker inspect`)
- Healthcheck command arguments
- Backend environment variable `REDIS_URL`
- Container logs and image layers

## Live-Verified Compose Architecture (`docker-compose.yml`)

1. Generate a strong secret outside Git (`./secrets/redis_password`, gitignored via `.gitignore` and excluded by both `.dockerignore` files):
   - **Windows dev host:** restrict NTFS ACLs to `SYSTEM`, `Administrators`, and the operator account (`icacls`). Note: Windows Docker Desktop bridges NTFS bind mounts through DrvFs/9p and always reports `0777` inside Linux containers; standalone Compose also ignores `uid`/`gid`/`mode` on local `file:` bind mounts.
   - **Native Linux host:** see options below — never assume `redis` group equals GID `999` (`redis:7-alpine` uses `uid=999(redis) gid=1000(redis)`; Compose sets `user: "999:999"` where GID `999` is `ping` in Alpine).
2. `redis` feeds `requirepass` over `stdin` (`exec redis-server - <<EOF`) with `read_only: true` and `tmpfs /tmp` (`mode=0700,uid=999,gid=999`), persisting AOF state to `/data` (`dir /data`, `appendonly yes`).
3. `backend` mounts `/run/secrets/redis_password` alongside credential-free `REDIS_URL=redis://redis:6379/0` and `REDIS_PASSWORD_FILE=/run/secrets/redis_password`. `Settings.resolved_redis_url()` reads it via `open_regular_file_no_follow` (rejecting symlinks, traversal, NUL bytes, and TOCTOU swaps).

## Native Linux Production Options (Mandatory Before Go-Live)

1. **Per-consumer `0400` secrets with Redis ACL user (strongest least privilege):**
   - Generate separate `0400` files: Redis ACL config owned by `999:999`, and a dedicated `REDIS_ACL_USER` password owned by `1001:1001` (`sentinel`) restricted to `+@read +@write +eval +zremrangebyscore +zcard +zrange +zadd +pexpire +ping -@admin`.
2. **Native Linux Compose shared group (`0440`):**
   - Set host file owner `root:<shared-gid>` and mode `0440`; add `group_add: ["<shared-gid>"]` to both `redis` and `backend`.
   - *(Verified on isolated WSL2 `tmpfs` with synthetic data: `redis` and `uid=1001` allowed, unrelated `uid=1002` denied.)*
3. **Docker Swarm Secrets (`tmpfs`-backed):**
   ```yaml
   secrets:
     - source: redis_password
       target: redis_password
       uid: "0"
       gid: "1050"
       mode: 0440
   ```
   *(Standalone Compose ignores `uid`/`gid`/`mode` outside Swarm with warning messages.)*
4. **Kubernetes Secrets:**
   - Mount via `secret.defaultMode: 0440` with `securityContext.fsGroup: 1050` on both `redis` and `backend` Pods (`readOnly: true`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`), ideally sourced from an external secret manager (Vault / KMS / Sealed Secrets).

## Verification Checklist (Re-run on Target Linux Host)
- `stat -c '%a %u:%g' /run/secrets/redis_password` confirms `0400` or `0440` (never `0777`).
- `ls -la /tmp` inside `sentinel_redis` shows no `redis.conf`.
- `ps aux` and `docker inspect` contain zero secret values or `--requirepass`.
- Unauthenticated `redis-cli ping` fails with `NOAUTH`; authenticated returns `PONG`.
- AOF write → `BGREWRITEAOF` → `docker restart` preserves written keys.
- Two backend workers share rate limits (`redis` backend).
- Stopping `redis` causes `/health/ready` and `/api/v1/auth/login` to fail closed with **HTTP `503`**; restarting recovers to **HTTP `200`**.
