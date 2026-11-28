# Corrección de errores: código Hamming de 7 bits (4 de datos + 3 de paridad)
#
# Las posiciones van de 1 a 7, de izquierda a derecha:
#
#   posición:  1      2      3      4      5      6      7
#   bit:       par1   par2   dato1  par4   dato2  dato3  dato4
#
# par1 revisa las posiciones 1, 3, 5, 7
# par2 revisa las posiciones 2, 3, 6, 7
# par4 revisa las posiciones 4, 5, 6, 7


def codificar(nibble):
    # nibble = número de 4 bits (de 0 a 15)
    # sacamos cada bit de los datos
    dato1 = (nibble >> 3) & 1
    dato2 = (nibble >> 2) & 1
    dato3 = (nibble >> 1) & 1
    dato4 = nibble & 1

    # bits de paridad (paridad par, se calculan con XOR)
    par1 = dato1 ^ dato2 ^ dato4
    par2 = dato1 ^ dato3 ^ dato4
    par4 = dato2 ^ dato3 ^ dato4

    # los acomodamos en su posición y armamos el número de 7 bits
    lista_bits = [par1, par2, dato1, par4, dato2, dato3, dato4]
    codigo = 0
    for bit in lista_bits:
        codigo = codigo * 2 + bit
    return codigo


def decodificar(codigo):
    # codigo = número de 7 bits
    # lo pasamos a una lista de bits
    # (agregamos un 0 al inicio para que lista_bits[1] sea la posición 1)
    texto_bits = format(codigo, "07b")
    lista_bits = [0]
    for caracter in texto_bits:
        lista_bits.append(int(caracter))

    # revisamos cada grupo de paridad
    revision1 = lista_bits[1] ^ lista_bits[3] ^ lista_bits[5] ^ lista_bits[7]
    revision2 = lista_bits[2] ^ lista_bits[3] ^ lista_bits[6] ^ lista_bits[7]
    revision4 = lista_bits[4] ^ lista_bits[5] ^ lista_bits[6] ^ lista_bits[7]

    # juntando las 3 revisiones nos da la posición del error (0 = no hubo error)
    posicion_error = revision4 * 4 + revision2 * 2 + revision1

    # si hubo error, volteamos ese bit para corregirlo
    if posicion_error != 0:
        lista_bits[posicion_error] = 1 - lista_bits[posicion_error]

    # los datos están en las posiciones 3, 5, 6 y 7
    datos = lista_bits[3] * 8 + lista_bits[5] * 4 + lista_bits[6] * 2 + lista_bits[7]

    return datos, posicion_error


def distancia_hamming(a: bytes, b: bytes) -> int:
    # Cuenta cuántos bits son distintos entre a y b
    # si no miden lo mismo no se pueden comparar bit por bit
    if len(a) != len(b):
        raise ValueError("a y b deben medir lo mismo")

    distintos = 0
    for i in range(len(a)):
        # el XOR da 1 justo en los bits que son diferentes
        diferencias = a[i] ^ b[i]
        # contamos esos unos
        distintos = distintos + bin(diferencias).count("1")
    return distintos


def distancia_minima() -> int:
    # Distancia mínima del código (7,4):
    # comparamos cada palabra de codificar() contra todas las demás
    # y nos quedamos con la distancia más chica
    palabras = []
    for numero in range(16):
        palabras.append(bytes([codificar(numero)]))

    minima = 8  # empezamos con un valor grande (un byte tiene 8 bits)
    for i in range(16):
        for j in range(i + 1, 16):
            distancia = distancia_hamming(palabras[i], palabras[j])
            if distancia < minima:
                minima = distancia
    return minima
