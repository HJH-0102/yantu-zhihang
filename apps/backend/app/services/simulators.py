from collections import deque
import heapq
from typing import Any


def quick_sort_steps(values: list[int]) -> dict[str, Any]:
    array=values.copy();steps=[]
    def sort(left:int,right:int)->None:
        if left>=right:return
        pivot=array[left];i,j=left,right;steps.append({"action":"select_pivot","array":array.copy(),"pivot":pivot,"range":[left,right]})
        while i<j:
            while i<j and array[j]>=pivot:j-=1
            while i<j and array[i]<=pivot:i+=1
            if i<j:array[i],array[j]=array[j],array[i];steps.append({"action":"swap","array":array.copy(),"indices":[i,j]})
        array[left],array[i]=array[i],array[left];steps.append({"action":"partition","array":array.copy(),"pivot_index":i});sort(left,i-1);sort(i+1,right)
    sort(0,len(array)-1);return {"result":array,"steps":steps,"pseudocode":"partition -> recurse left -> recurse right"}


def merge_sort_steps(values:list[int])->dict[str,Any]:
    array=values.copy();steps=[]
    width=1
    while width<len(array):
        for left in range(0,len(array),2*width):
            mid=min(left+width,len(array));right=min(left+2*width,len(array));array[left:right]=sorted(array[left:right]);steps.append({"action":"merge","array":array.copy(),"range":[left,right-1]})
        width*=2
    return {"result":array,"steps":steps,"pseudocode":"split -> merge sorted halves"}


def bfs_steps(graph:dict[str,list[str]],start:str)->dict[str,Any]:
    queue=deque([start]);seen={start};order=[];steps=[]
    while queue:
        node=queue.popleft();order.append(node);steps.append({"action":"visit","node":node,"queue":list(queue),"visited":order.copy()})
        for nxt in graph.get(node,[]):
            if nxt not in seen:seen.add(nxt);queue.append(nxt)
    return {"result":order,"steps":steps,"pseudocode":"enqueue start; repeatedly dequeue and enqueue unseen neighbors"}


def dijkstra_steps(graph:dict[str,list[list[Any]]],start:str)->dict[str,Any]:
    distances={node:float("inf") for node in graph};distances[start]=0;heap=[(0,start)];steps=[]
    while heap:
        distance,node=heapq.heappop(heap)
        if distance!=distances[node]:continue
        for neighbor,weight in graph.get(node,[]):
            candidate=distance+int(weight)
            if candidate<distances.get(neighbor,float("inf")):distances[neighbor]=candidate;heapq.heappush(heap,(candidate,neighbor));steps.append({"action":"relax","edge":[node,neighbor],"distances":distances.copy()})
    return {"result":distances,"steps":steps,"pseudocode":"extract minimum; relax outgoing edges"}


def round_robin_steps(bursts:list[int],quantum:int)->dict[str,Any]:
    remaining=bursts.copy();queue=deque(range(len(bursts)));time=0;steps=[]
    while queue:
        process=queue.popleft();run=min(quantum,remaining[process]);remaining[process]-=run;steps.append({"action":"run","process":f"P{process+1}","start":time,"end":time+run,"remaining":remaining.copy()});time+=run
        if remaining[process]>0:queue.append(process)
    return {"result":{"total_time":time},"steps":steps,"pseudocode":"each ready process receives one time quantum"}


def lru_steps(reference:list[int],frames:int)->dict[str,Any]:
    memory=[];faults=0;steps=[]
    for page in reference:
        hit=page in memory
        if hit:memory.remove(page)
        else:
            faults+=1
            if len(memory)>=frames:memory.pop(0)
        memory.append(page);steps.append({"action":"hit" if hit else "fault","page":page,"frames":memory.copy(),"faults":faults})
    return {"result":{"faults":faults,"frames":memory},"steps":steps,"pseudocode":"replace least recently used page"}


def cache_mapping_steps(addresses:list[int],block_size:int,sets:int)->dict[str,Any]:
    steps=[]
    for address in addresses:
        block=address//block_size;steps.append({"action":"map","address":address,"block":block,"set":block%sets,"tag":block//sets,"offset":address%block_size})
    return {"result":steps[-1] if steps else {},"steps":steps,"pseudocode":"address = tag | set | offset"}


def tcp_handshake_steps()->dict[str,Any]:
    steps=[{"action":"SYN","from":"client","to":"server","seq":100},{"action":"SYN-ACK","from":"server","to":"client","seq":300,"ack":101},{"action":"ACK","from":"client","to":"server","seq":101,"ack":301}]
    return {"result":{"state":"ESTABLISHED"},"steps":steps,"pseudocode":"SYN -> SYN-ACK -> ACK"}


SIMULATORS={"quick_sort":quick_sort_steps,"merge_sort":merge_sort_steps,"bfs":bfs_steps,"dijkstra":dijkstra_steps,"round_robin":round_robin_steps,"lru":lru_steps,"cache_mapping":cache_mapping_steps,"tcp_handshake":lambda **_:tcp_handshake_steps()}


def run_simulator(simulator_type:str,parameters:dict[str,Any])->dict[str,Any]:
    if simulator_type not in SIMULATORS:raise ValueError(f"未知模拟器：{simulator_type}")
    return SIMULATORS[simulator_type](**parameters)

