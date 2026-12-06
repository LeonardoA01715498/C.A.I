import socket
import mysql.connector

HOST = '0.0.0.0'
PORT = 5000

# Valores físicos de tu canal en centimetros
ALTURA_BORDO_CM = 100.0   # Altura total del canal en cm
UMBRAL_ALERTA_CM = 20.0   # Espacio libre mínimo antes de marcar PELIGRO
AREA_TUBO_CM2 = 20.0      # Área aprox. del tubo

def conectar_bd():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        database="monitoreo_canal"
    )

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((HOST, PORT))
    s.listen()
    print(f"Escuchando al ESP32 en puerto {PORT} (formato 5 valores por línea)...")
    
    while True:
        conn, addr = s.accept()
        with conn:
            print(f"ESP32 conectado desde: {addr}")
            lluvia_anterior = None
            
            while True:
                datos = conn.recv(1024)
                if not datos:
                    break
                
                for linea in datos.decode('utf-8').splitlines():
                    partes = linea.strip().split(',')
                    
                    # Verificamos que vengan los 5 datos exactos en la línea
                    if len(partes) == 5:
                        try:
                            dist_cm = float(partes[0])
                            caudal_lmin = float(partes[1])
                            pulsos_flujo = int(partes[2])
                            lluvia_acum = float(partes[3])
                            pulsos_hall = int(partes[4])
                            
                            # Calculamos cuánto llovió en este intervalo de 5 segundos
                            if lluvia_anterior is None or lluvia_acum < lluvia_anterior:
                                lluvia_paso = 0.0
                            else:
                                lluvia_paso = round(lluvia_acum - lluvia_anterior, 2)
                            lluvia_anterior = lluvia_acum

                            # Cálculos para la base de datos
                            velocidad_cms = round((caudal_lmin * 16.667) / AREA_TUBO_CM2, 2)
                            intensidad_mmh = round(lluvia_paso * 720.0, 2) # 720 intervalos de 5s en 1 hora

                            db = conectar_bd()
                            cursor = db.cursor()
                            
                            cursor.execute(
                                "INSERT INTO profundidad (distancia_superficie_m, altura_bordo_m, umbral_alerta_m) VALUES (%s, %s, %s)",
                                (dist_cm, ALTURA_BORDO_CM, UMBRAL_ALERTA_CM)
                            )
                            cursor.execute(
                                "INSERT INTO flujo (caudal_m3_s, velocidad_m_s) VALUES (%s, %s)",
                                (caudal_lmin, velocidad_cms)
                            )
                            cursor.execute(
                                "INSERT INTO lluvia (lluvia_mm, intensidad_mm_h) VALUES (%s, %s)",
                                (lluvia_paso, intensidad_mmh)
                            )
                            
                            db.commit()
                            cursor.close()
                            db.close()
                            
                            print(f"OK -> Dist: {dist_cm} cm | Caudal: {caudal_lmin} L/min ({pulsos_flujo} pulsos) | Lluvia: {lluvia_paso} mm ({pulsos_hall} pulsos)")
                        except Exception as e:
                            print(f"Error procesando datos '{linea}': {e}")
                    else:
                        print(f"Línea incompleta ignorada: {linea}")
