# ─────────────────────────────────────────────────────────────────────────────
# SDR Passive Recon — Frontend (React build servi en statique)
# REACT_APP_BACKEND_URL est figé à la compilation (le navigateur de l'hôte
# atteint le backend via http://localhost:8001).
# ─────────────────────────────────────────────────────────────────────────────
FROM node:20-bookworm-slim AS build

WORKDIR /app/frontend
ENV CI=false \
    GENERATE_SOURCEMAP=false

COPY package.json yarn.lock ./
RUN yarn install --frozen-lockfile

COPY . .
ARG REACT_APP_BACKEND_URL=http://localhost:8001
ENV REACT_APP_BACKEND_URL=$REACT_APP_BACKEND_URL
RUN yarn build

# ── Étape de service (statique, SPA fallback) ──
FROM node:20-bookworm-slim
WORKDIR /app
RUN yarn global add serve
COPY --from=build /app/frontend/build ./build
EXPOSE 3000
CMD ["serve", "-s", "build", "-l", "3000"]
