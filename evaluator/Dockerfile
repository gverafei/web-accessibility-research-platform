FROM node:24.21.0-alpine3.24

WORKDIR /evaluator
ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
# Noto fonts for scripts the base image lacked (Arabic, Indic, Thai,
# Ethiopic, Khmer...), otherwise drawn blank and rejected by the capture verifier.
# Exact browser and font versions, so a rebuild cannot change
# Axe or Lighthouse measurements mid-study. If Alpine drops them, the build fails visibly.
RUN apk upgrade --no-cache && apk add --no-cache chromium=158.0.8127.107-r0 font-noto-cjk=0_git20220127-r1 harfbuzz=13.2.1-r0 freetype=2.14.3-r0 fontconfig=2.17.1-r1 \
    font-noto-arabic=2026.12.01-r0 font-noto-armenian=2026.12.01-r0 font-noto-bengali=2026.12.01-r0 font-noto-devanagari=2026.12.01-r0 font-noto-ethiopic=2026.12.01-r0 font-noto-georgian=2026.12.01-r0 font-noto-khmer=2026.12.01-r0 font-noto-sinhala=2026.12.01-r0 font-noto-tamil=2026.12.01-r0 font-noto-thai=2026.12.01-r0 && \
    npm install --global npm@12.2.0 --ignore-scripts --no-audit --no-fund

# WebGL without a GPU; same version as the browser above.
RUN apk add --no-cache chromium-swiftshader=158.0.8127.107-r0

COPY package.json package-lock.json /evaluator/
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund && \
    rm -rf /root/.npm /usr/local/lib/node_modules/npm \
           /usr/local/lib/node_modules/corepack /opt/yarn-* && \
    rm -f /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
          /usr/local/bin/yarn /usr/local/bin/yarnpkg
COPY . /evaluator/
# Chromium 158 turns http into https without falling back, so a site without https never opened
# (ucv.ve). A policy, not a flag: a second --disable-features would erase the launchers' own list.
RUN mkdir -p /etc/chromium/policies/managed && echo '{"HttpsOnlyMode":"disallowed","HttpsUpgradesEnabled":false}' > /etc/chromium/policies/managed/http.json

EXPOSE 3000
CMD ["node", "server.js"]
