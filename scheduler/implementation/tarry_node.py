import random
import uuid
from typing import List, Any, Dict

from scheduler.abstract.abstract_node import AbstractNode
from scheduler.core.action import Action
from scheduler.core.mailbox import Mailbox
from scheduler.core.node_response import NodeResponse


class TarryNode(AbstractNode):

    def __init__(self, node_id: uuid.UUID, neighbors: List[uuid.UUID]):
        self.node_id = node_id
        self.mailbox = Mailbox()
        self.neighbors = neighbors
        self.data = 0
        self.transactions = []
        self.parent = None
        self.visited_first_time = False
        self.visited = 0

        # Lamport logical clock
        self.lamport_clock = 0
        self.vector_clock: Dict[uuid.UUID, int] = {self.node_id: 0}

    def _short_id(self, uid: uuid.UUID) -> str:
        return str(uid).split('-')[-1] if uid else "None"

    def _fmt_vector(self) -> str:
        """Компактний вигляд векторного годинника: {id: val}"""
        return "{" + ", ".join([f"{self._short_id(k)}:{v}" for k, v in self.vector_clock.items()]) + "}"

    def _log(self, event: str, details: str = ""):
        """Єдиний формат логування"""
        prefix = f"[{self._short_id(self.node_id)}]"
        clock = f"L:{self.lamport_clock} V:{self._fmt_vector()}"
        print(f"{prefix:<8} | {clock:<25} | {event:<12} | {details}")

    # --- Годинники ---
    def _lamport_tick(self) -> None:
        self.lamport_clock += 1

    def _lamport_receive(self, incoming_ts: int) -> None:
        self.lamport_clock = max(self.lamport_clock, incoming_ts) + 1

    # Vector clock helpers
    def _vector_tick(self) -> None:
        self.vector_clock[self.node_id] = self.vector_clock.get(self.node_id, 0) + 1

    def _vector_receive(self, incoming_vector: Dict[uuid.UUID, int]) -> None:
        for pid, ts in incoming_vector.items():
            self.vector_clock[pid] = max(self.vector_clock.get(pid, 0), ts)
        self.vector_clock[self.node_id] = self.vector_clock.get(self.node_id, 0) + 1

    def process_action(self, message: Action) -> NodeResponse:
        self.visited += 1
        new_message = self.process_message(message)
        if new_message is None:
            return NodeResponse([])
        receiver = list(new_message.keys())[0]
        return NodeResponse([Action(new_message[receiver], receiver, '11111')])

    def process_message(self, message: Action):
        m_type = message.data.get('message_type', 'Unknown')
        sender = self._short_id(message.data.get('sender_id'))

        self._log("RECEIVE", f"Type: {m_type} from {sender}")

        if m_type == 'New':
            outbox_messages = self.start_wave(message.data)
        elif m_type == 'Offer':
            outbox_messages = self.receive_offer(message.data)
        else:
            outbox_messages = {}

        return outbox_messages

    def start_wave(self, message: dict[str, Any]) -> Dict[uuid.UUID, List[Any]]:
        transaction_data = message.get("transaction_data")
        receiver = random.choice(self.neighbors)
        self.data = transaction_data
        self.transactions.append(receiver)
        self.visited_first_time = True

        # Local send event: update clocks
        self._lamport_tick()
        self._vector_tick()

        offer = {
            'sender_id': self.node_id,
            'transaction_data': transaction_data,
            'message_type': "Offer",
            'lamport_ts': self.lamport_clock,
            'vector_ts': self.vector_clock.copy(),
        }

        self._log("START", f"Target: {self._short_id(receiver)}, Data: {transaction_data}")
        return {receiver: offer}

    def receive_offer(self, message: Dict[Any, Any]) -> Dict[uuid.UUID, List[Any]]:
        incoming_ts = message.get('lamport_ts', 0)
        incoming_vector = message.get('vector_ts', {})

        # Receive event: merge clocks
        self._lamport_receive(incoming_ts)
        if isinstance(incoming_vector, dict):
            self._vector_receive(incoming_vector)

        if not self.visited_first_time:
            self.visited_first_time = True
            self.parent = message.get("sender_id")
            self.data = message.get("transaction_data")
            self._log("FIRST VISIT", f"Parent: {self._short_id(self.parent)}")

        receiver = None
        for neighbor in self.neighbors:
            if neighbor != self.parent and neighbor not in self.transactions:
                receiver = neighbor
                self.transactions.append(receiver)
                break

        if receiver is None and self.parent:
            receiver = self.parent
            self._log("BACKTRACK", f"Returning to parent: {self._short_id(self.parent)}")

        if receiver is None:
            self._log("TERMINATE", "Algorithm finished for this node.")
            return None

        self._lamport_tick()
        self._vector_tick()

        offer = {
            'sender_id': self.node_id,
            'transaction_data': message.get("transaction_data"),
            'message_type': "Offer",
            'lamport_ts': self.lamport_clock,
            'vector_ts': self.vector_clock.copy(),
        }

        self._log("FORWARD", f"To: {self._short_id(receiver)}")
        return {receiver: offer}
