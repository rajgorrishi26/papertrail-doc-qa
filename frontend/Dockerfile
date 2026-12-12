# ============================================================================
# PaperTrail frontend image (Next.js)
# Build context is ./frontend (set in docker-compose.yml), so paths here are
# relative to the frontend folder itself.
#
# NEXT_PUBLIC_* variables are BUILD-TIME inlined into the browser bundle by
# Next.js — a compose runtime env would never reach client code, so the API
# URL must arrive as a build ARG before `npm run build` (docker-compose.yml
# passes it). Non-localhost deploys set the build arg, not the runtime env.
# ============================================================================

FROM node:20-alpine

WORKDIR /app

ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL

# Install dependencies first — this layer is cached until package.json changes
COPY package.json ./
RUN npm install

# Copy the app source and produce the production build
COPY . .
RUN npm run build

EXPOSE 3000
CMD ["npm", "run", "start"]
