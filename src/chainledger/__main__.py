import uvicorn

from chainledger.config import Settings


def main() -> None:
    settings = Settings()
    uvicorn.run(
        "chainledger.api.app:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
    )


if __name__ == "__main__":
    main()
