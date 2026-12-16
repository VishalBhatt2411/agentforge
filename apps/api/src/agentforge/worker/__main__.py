from agentforge.core.config import get_settings
from agentforge.core.logging import configure_logging
from agentforge.worker.runner import run_forever

if __name__ == "__main__":
    configure_logging(get_settings().log_level)
    run_forever()
