"""
Inventory-Accounting-AI — Base Vision Agent
Core loop: screenshot → Claude Vision → action → repeat.
"""

import base64
import time
import logging
from io import BytesIO
from abc import ABC, abstractmethod

import pyautogui
from PIL import Image
from anthropic import Anthropic

logger = logging.getLogger(__name__)


class BaseVisionAgent(ABC):
    """
    Core agent loop for vision-based UI automation.
    Subclass this and implement `get_system_prompt` and `parse_action`.
    """

    def __init__(self, api_key: str, dry_run: bool = True, delay: float = 0.5):
        self.client  = Anthropic(api_key=api_key)
        self.dry_run = dry_run
        self.delay   = delay
        self.history = []
        self.audit   = []

        # PyAutoGUI safety — move mouse to corner to abort
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE    = delay

    def capture_screen(self) -> str:
        """Capture current screen as base64 JPEG."""
        screenshot = pyautogui.screenshot()
        buf = BytesIO()
        screenshot.save(buf, format="JPEG", quality=85)
        return base64.b64encode(buf.getvalue()).decode()

    def ask_claude(self, task_context: str, screenshot_b64: str) -> dict:
        """Send screenshot to Claude Vision and get next action."""
        self.history.append({
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/jpeg", "data": screenshot_b64},
                },
                {
                    "type": "text",
                    "text": f"Current task: {task_context}\n\nWhat is the next action to take? Respond as JSON with keys: action (click/type/navigate/done/error), target (description of where to click or what to type), value (for type actions), reason (why this action).",
                },
            ],
        })

        response = self.client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=500,
            system=self.get_system_prompt(),
            messages=self.history,
        )

        reply = response.content[0].text
        self.history.append({"role": "assistant", "content": reply})
        return self.parse_action(reply)

    def execute_action(self, action: dict) -> bool:
        """Execute a parsed action. Returns True if task is complete."""
        act = action.get("action", "error")
        logger.info(f"Action: {act} | Target: {action.get('target')} | Reason: {action.get('reason')}")

        self.audit.append({
            "timestamp": time.time(),
            "action": action,
            "dry_run": self.dry_run,
        })

        if act == "done":
            return True
        if act == "error":
            raise RuntimeError(f"Agent error: {action.get('reason')}")
        if self.dry_run:
            logger.info("[DRY RUN] Would execute: %s", action)
            return False

        if act == "click":
            # In real use, Claude would provide coordinates or we'd use image matching
            # Here we log the intended action
            logger.info("CLICK: %s", action.get("target"))
        elif act == "type":
            pyautogui.typewrite(str(action.get("value", "")), interval=0.05)
        elif act == "navigate":
            logger.info("NAVIGATE: %s", action.get("target"))

        time.sleep(self.delay)
        return False

    def run(self, task: str, max_steps: int = 30) -> dict:
        """Run the agent loop until done or max_steps reached."""
        logger.info("Starting agent: %s", task)
        for step in range(max_steps):
            screenshot = self.capture_screen()
            action     = self.ask_claude(task, screenshot)
            done       = self.execute_action(action)
            if done:
                logger.info("Task complete after %d steps", step + 1)
                return {"status": "success", "steps": step + 1, "audit": self.audit}

        return {"status": "max_steps_reached", "steps": max_steps, "audit": self.audit}

    @abstractmethod
    def get_system_prompt(self) -> str:
        """Return the system prompt for this agent's specific task."""
        pass

    @abstractmethod
    def parse_action(self, reply: str) -> dict:
        """Parse Claude's text reply into a structured action dict."""
        pass
