
import aio_pika
import json
import logging

from app.core.config import settings

from app.agents.state import AgentState


logger = logging.getLogger(__name__)


class MemoryPersistenceWorker:
    def __init__(self, queue_name: str = "memory_persistence_queue"):
        self.queue_name = queue_name
        self.connection = None
        self.channel = None
        self.queue = None
        self.dead_letter_queue = None
        self.running = False
        self.dead_letter_queue_name = (
            "memory_persistence_dead"
            if queue_name == "memory_persistence_queue"
            else f"{queue_name}_dead"
        )

    async def connect(self):
        self.connection = await aio_pika.connect_robust(
            settings.rabbitmq_url
        )

        self.channel = await self.connection.channel(
            publisher_confirms=True,
            on_return_raises=True
        )

        self.dead_letter_queue = await self.channel.declare_queue(
            self.dead_letter_queue_name,
            durable=True
        )

        self.queue = await self.channel.declare_queue(
            self.queue_name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": self.dead_letter_queue_name
            }
        )
        logger.info("Memory persistence RabbitMQ queues declared")

    async def start(self):
        await self.connect()

        await self.channel.set_qos(prefetch_count=1)

        self.running = True

        await self.queue.consume(self.handle_message)

        logger.info("Memory persistence worker started")

    async def publish(self, state: AgentState, memory_thread_id: str):
        if self.channel is None or self.channel.is_closed:
            raise RuntimeError("RabbitMQ channel is not connected")

        data = {
            "state": state.model_dump(mode="json"),
            "memory_thread_id": memory_thread_id
        }

        message = aio_pika.Message(
            body=json.dumps(data).encode("utf-8"),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT
        )

        await self.channel.default_exchange.publish(
            message,
            routing_key=self.queue_name,
            mandatory=True
        )

        logger.info(
            "Published memory persistence job for user %s",
            state.user_id
        )

    async def handle_message(self, message: aio_pika.IncomingMessage):
        async with message.process(requeue=False):
            data = json.loads(message.body.decode("utf-8"))

            state = AgentState.model_validate(data["state"])
            memory_thread_id = data["memory_thread_id"]

            await self.agent_coordinator._handle_memory_timeout(
                memory_thread_id,
                state
            )

            logger.info(
                "Memory timeout handled for thread %s",
                memory_thread_id
            )

    async def stop(self):
        self.running = False

        if self.connection and not self.connection.is_closed:
            await self.connection.close()

        logger.info("Memory persistence worker stopped")
