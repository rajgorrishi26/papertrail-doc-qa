# ============================================================================
# PaperTrail frontend image (Next.js)
# Two-stage style: install deps first (cached layer), then build.
# ============================================================================

FROM node:20-alpine

WORKDIR /app

# Install dependencies first — this layer is cached until package.json changes
COPY frontend/package.json ./
RUN npm install

# Copy the app source and produce the production build
COPY frontend/ ./
RUN npm run build

EXPOSE 3000
CMD ["npm", "run", "start"]
