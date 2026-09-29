AVR:

cd ~/master-projekt/m2-static-lib/avr
make clean
make flash
screen /dev/ttyUSB0 9600

Report: 
cd ~/master-projekt/host
python3 uart_host_report.py --port /dev/ttyUSB0 --baud 9600


STM32:

cd ~/master-projekt/m1-stm32
make clean
make flash
screen /dev/ttyACM0 115200

Report:
cd ~/master-projekt/host
python3 uart_host_report.py --port /dev/ttyACM0 --baud 115200
