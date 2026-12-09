"""Console script ``drtc-consult`` (see ``[project.scripts]``)."""

from drtc_chatbot.bootstrap.container import consultation_module
from drtc_chatbot.contexts.consultation.presentation.cli.app import build_app


def main() -> None:
    build_app(consultation_module)()


if __name__ == "__main__":
    main()
