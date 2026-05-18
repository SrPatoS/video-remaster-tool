# AI Video Remaster

Projeto Python para remasterizar trechos de videos antigos ou de baixa qualidade usando FFmpeg, Real-ESRGAN, RIFE e uma interface grafica com PySide6.

O foco do projeto e pegar um video longo, selecionar apenas um trecho, gerar um preview rapido e depois exportar uma versao melhorada preservando o audio original.

## Funcionalidades

- Interface grafica com PySide6.
- Player de video com play/pause, barra de progresso e tempo atual.
- Marcacao de tempo inicial e tempo final.
- Processamento apenas do trecho selecionado.
- Upscale em resolucao original, 2x ou 4x.
- FPS original, 30 FPS ou 60 FPS.
- Real-ESRGAN para upscale/restauracao quando disponivel.
- RIFE para interpolacao de frames quando disponivel.
- Denoise leve e sharpen leve com OpenCV.
- Preservacao do audio original.
- Exportacao final em H.264.
- Preview rapido do frame atual.
- Comparacao antes/depois lado a lado.
- Slider estilo Photoshop para comparar original e processado.
- Zoom do preview.
- Botao para salvar preview como PNG.
- Logs em tempo real.
- Barra de progresso, ETA e FPS aproximado de processamento.
- Cancelamento do processamento.
- Fallback para OpenCV quando Real-ESRGAN/RIFE nao estiverem disponiveis.
- Deteccao de FFmpeg, FFprobe, GPU NVIDIA e CUDA/PyTorch.

## Estrutura

```text
project/
├── main.py
├── gui.py
├── processor.py
├── ffmpeg_utils.py
├── upscale.py
├── interpolate.py
├── config.py
├── downloader.py
├── requirements.txt
├── README.md
├── models/
├── temp/
└── output/
```

## Requisitos

- Windows.
- Python 3.10, 3.11 ou 3.12.
- FFmpeg instalado e disponivel no PATH.
- GPU NVIDIA opcional.
- CUDA/PyTorch opcional.

Neste computador, Python 3.12 foi usado com sucesso.

## Instalacao

Abra o PowerShell na pasta do projeto:

```powershell
cd D:\my-repos\remakes
```

Crie o ambiente virtual:

```powershell
py -3.12 -m venv .venv
```

Ative o ambiente:

```powershell
.\.venv\Scripts\Activate.ps1
```

Atualize o pip:

```powershell
python -m pip install --upgrade pip
```

Instale as dependencias:

```powershell
pip install -r requirements.txt
```

Execute:

```powershell
python main.py
```

Tambem da para executar sem ativar a venv:

```powershell
D:\my-repos\remakes\.venv\Scripts\python.exe D:\my-repos\remakes\main.py
```

## Instalando FFmpeg

O aplicativo precisa de `ffmpeg` e `ffprobe`.

Opcao recomendada com Winget:

```powershell
winget install Gyan.FFmpeg
```

Depois teste:

```powershell
ffmpeg -version
ffprobe -version
```

Se os comandos nao forem encontrados, reinicie o terminal ou adicione a pasta `bin` do FFmpeg ao PATH.

Site oficial:

<https://www.ffmpeg.org/download.html>

## Real-ESRGAN

Real-ESRGAN e usado para upscale inteligente e restauracao de detalhes.

O app tenta baixar automaticamente o executavel Windows quando voce ativa `Ativar Real-ESRGAN` com upscale `2x` ou `4x`.

Local esperado:

```text
models/tools/realesrgan-ncnn-vulkan/realesrgan-ncnn-vulkan.exe
```

Download manual:

<https://github.com/xinntao/Real-ESRGAN/releases>

Use o ZIP Windows chamado parecido com:

```text
realesrgan-ncnn-vulkan-YYYYMMDD-windows.zip
```

Importante: se no log aparecer `Usando fallback OpenCV`, entao o Real-ESRGAN nao foi usado. Quando estiver funcionando, o log deve mostrar algo parecido com:

```text
Usando Real-ESRGAN no preview: scale=4x | ...
```

## RIFE

RIFE e usado para interpolar frames, por exemplo transformar um video de 29.97 FPS em 60 FPS.

Local esperado:

```text
models/tools/rife-ncnn-vulkan/rife-ncnn-vulkan.exe
```

Download manual:

<https://github.com/nihui/rife-ncnn-vulkan/releases>

RIFE quase nao muda nada no preview de um frame parado. Ele faz diferenca no video final, principalmente em movimento.

## CUDA e GPU

CUDA nao e obrigatorio para este projeto.

Os executaveis `realesrgan-ncnn-vulkan` e `rife-ncnn-vulkan` usam Vulkan, entao podem usar GPU mesmo sem PyTorch CUDA instalado.

O app mostra no log:

- caminho do FFmpeg;
- caminho do FFprobe;
- GPU NVIDIA detectada;
- se PyTorch CUDA esta disponivel.

Se aparecer:

```text
CUDA/PyTorch: nao disponivel
```

isso nao significa necessariamente que a GPU nao sera usada pelo Real-ESRGAN/RIFE.

Driver/CUDA oficial:

<https://developer.nvidia.com/cuda-downloads>

PyTorch:

<https://pytorch.org/get-started/locally/>

## Como usar

1. Abra o app com `python main.py`.
2. Clique em `Selecionar video`.
3. Navegue ate o comeco do trecho desejado.
4. Clique em `Marcar inicio`.
5. Navegue ate o final do trecho.
6. Clique em `Marcar fim`.
7. Escolha upscale, FPS e filtros.
8. Clique em `Gerar Preview`.
9. Confira o antes/depois no painel da direita.
10. Se ficou bom, clique em `Processar`.
11. O video final sera salvo em `output/` ou na pasta escolhida.

## O que cada opcao faz

`Upscale`

- `Original`: mantem a resolucao original.
- `2x`: dobra largura e altura.
- `4x`: quadruplica largura e altura.

`FPS`

- `Original`: mantem o FPS do video.
- `30`: exporta em 30 FPS.
- `60`: exporta em 60 FPS.

`Ativar Real-ESRGAN`

Usa IA para upscale e restauracao. Precisa estar junto com `2x` ou `4x` para fazer sentido.

`Ativar RIFE`

Cria frames intermediarios para deixar movimento mais suave. Use principalmente com `FPS: 60`.

`Ativar denoise leve`

Remove um pouco de ruido/granulado. Pode suavizar detalhes se usado demais.

`Ativar sharpen leve`

Aumenta a nitidez aparente. Pode destacar artefatos se o video estiver muito comprimido.

## Configuracoes sugeridas

Para show antigo em 480p:

```text
Upscale: 4x
FPS: Original
Real-ESRGAN: ligado
RIFE: desligado
Denoise leve: ligado
Sharpen leve: ligado
```

Para exportar em 60 FPS:

```text
Upscale: 2x ou 4x
FPS: 60
Real-ESRGAN: ligado
RIFE: ligado
Denoise leve: opcional
Sharpen leve: ligado
```

Para teste rapido:

```text
Upscale: 2x
FPS: Original
Real-ESRGAN: ligado
RIFE: desligado
```

## Preview

O botao `Gerar Preview` pega o frame atual do player e aplica as configuracoes selecionadas.

O preview salva arquivos temporarios em:

```text
temp/previews/
```

Use o zoom em `200%` ou `300%` para ver melhor a diferenca.

O slider de comparacao mostra:

- lado esquerdo: processado;
- lado direito: original.

O botao `Salvar preview PNG` salva a imagem processada.

## Saida final

O video final e salvo na pasta de saida configurada na interface.

Nome aproximado:

```text
nome_do_video_remaster_4x_fps_original.mp4
```

ou:

```text
nome_do_video_remaster_4x_60fps.mp4
```

## Observacoes importantes

- 4K 60 FPS pode demorar bastante.
- Um video de 640x480 em 4x vira 2560x1920, nao exatamente 3840x2160, porque mantem proporcao 4:3.
- Real-ESRGAN melhora detalhes aparentes, mas nao recupera informacao que nao existe no video original.
- Frames com muito motion blur podem continuar borrados.
- RIFE melhora fluidez, nao nitidez.
- Denoise pode reduzir ruido, mas tambem pode remover textura fina.
- Sharpen pode melhorar contornos, mas tambem pode evidenciar compressao.

## Solucao de problemas

### `No suitable Python runtime found`

Veja os Pythons instalados:

```powershell
py -0p
```

Depois use uma versao existente, por exemplo:

```powershell
py -3.12 -m venv .venv
```

### `ModuleNotFoundError: No module named 'PySide6'`

Ative a venv e instale dependencias:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Preview aumenta mas quase nao muda

Confira o log. Se aparecer:

```text
Usando fallback OpenCV
```

o Real-ESRGAN nao esta sendo usado.

Se aparecer:

```text
Usando Real-ESRGAN
```

ele esta funcionando. Nesse caso, use zoom maior para comparar detalhes.

### FFmpeg nao encontrado

Instale:

```powershell
winget install Gyan.FFmpeg
```

Feche e abra o PowerShell depois da instalacao.

### RIFE nao muda o preview

Normal. RIFE trabalha com movimento entre frames. O preview e um frame unico.

### O processamento esta muito lento

Tente:

- processar um trecho menor;
- usar `2x` em vez de `4x`;
- deixar RIFE desligado;
- testar primeiro com preview;
- fechar outros programas que usam GPU/VRAM.

## Licencas e creditos

Este projeto usa ferramentas externas:

- FFmpeg: <https://ffmpeg.org/>
- Real-ESRGAN: <https://github.com/xinntao/Real-ESRGAN>
- RIFE NCNN Vulkan: <https://github.com/nihui/rife-ncnn-vulkan>
- PySide6: <https://doc.qt.io/qtforpython/>
- OpenCV: <https://opencv.org/>

Verifique as licencas de cada projeto antes de redistribuir builds ou modelos.
