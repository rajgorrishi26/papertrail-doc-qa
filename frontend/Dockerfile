# ============================================================================
# PaperTrail frontend image (Next.js)
# Build context is ./frontend (set in docker-compose.yml), so paths here are
# relative to the frontend folder itself.
# ============================================================================

FROM node:20-alpine

WORKDIR /app

# Install dependencies first — this layer is cached until package.json changes
COPY package.json ./
RUN npm install

# Copy the app source and produce the production build
COPY . .
RUN npm run build

EXPOSE 3000
CMD ["npm", "run", "start"]
