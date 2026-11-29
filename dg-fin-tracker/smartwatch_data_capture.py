import asyncio
from bleak import BleakClient, BleakScanner

async def run():
    print("Scanning nearby Bluetooth Low Energy(BLE) Devices...")
    devices = await BleakScanner.discover()
    for d in devices:
        print("Name: {d.name} -- Address: {d.address}")

asyncio.run(run())
