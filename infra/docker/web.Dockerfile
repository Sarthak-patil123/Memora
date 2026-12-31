FROM node:22-bookworm-slim AS dev
WORKDIR /srv
COPY package*.json ./
RUN npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY src src
RUN chown node /srv/node_modules
USER node
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
