FROM node:22-bookworm-slim

# Chrome Headless Shell shared library deps (required by Remotion)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 libdbus-1-3 libatk1.0-0 libgbm-dev libasound2 \
    libxrandr2 libxkbcommon-dev libxfixes3 libxcomposite1 \
    libxdamage1 libatk-bridge2.0-0 libpango-1.0-0 libcairo2 libcups2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install deps and download Chrome Headless Shell
COPY package.json package-lock.json ./
RUN npm ci --omit=dev && npx remotion browser ensure

# Copy source
COPY src/ src/
COPY public/ public/
COPY server.mjs render_cards.mjs remotion.config.ts tsconfig.json ./
COPY postcss.config.mjs ./

EXPOSE 3100
CMD ["node", "server.mjs"]
