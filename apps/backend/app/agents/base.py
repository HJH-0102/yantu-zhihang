from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from pydantic import BaseModel

InputT=TypeVar("InputT",bound=BaseModel);OutputT=TypeVar("OutputT",bound=BaseModel)


class Agent(ABC,Generic[InputT,OutputT]):
    name:str
    description:str
    input_schema:type[InputT]
    output_schema:type[OutputT]

    @abstractmethod
    async def run(self,context:dict[str,object],input_data:InputT)->OutputT:...

