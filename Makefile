.PHONY: install dev test lint up down logs

install:  ## Поставить зависимости
	uv sync

dev:  ## Запустить локально с автоперезагрузкой на http://127.0.0.1:8000/cb_rf/docs
	uv run uvicorn app.main:create_app --factory --reload

test:  ## Тесты
	uv run pytest -q

lint:  ## Линтер и форматирование
	uv run ruff check .
	uv run ruff format --check .

up:  ## Собрать и запустить в Docker
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f api
