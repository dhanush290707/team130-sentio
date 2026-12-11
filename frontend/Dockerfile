FROM node:20-alpine

WORKDIR /app

COPY frontend/ ./

RUN if [ -f package.json ]; then npm install; fi

EXPOSE 5173

CMD ["sh", "-c", "if [ -f package.json ]; then npm install && npm run dev -- --host 0.0.0.0; else echo 'Frontend scaffolded. Initialize Vite (package.json) in frontend/ to start the dev server.' && tail -f /dev/null; fi"]
