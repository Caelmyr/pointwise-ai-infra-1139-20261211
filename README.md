# GlazeWash 釉雾底版工坊

## 本机运行（Python 3.11 标准库）

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*.py'
./run --room work/demo demo
./run --room work/fault fault-replay
./run --room work/bench bench --count 20
```

日常演练用独立版房与印台账本验证样张、签单、实际压印耗料和回执。故障回放核对包含已印窗的请求和后续合法印刷。基准统计实际完成窗、吞吐量、批次时延与 Python 峰值内存。

## 从底版复核到印台

```sh
./run --room work/proof form examples/form.json
./run --room work/proof receive celadon examples/east.json
./run --room work/proof receive celadon examples/west.json
./run --room work/proof audit celadon
./run --room work/proof issue celadon separate
./run --room work/proof export celadon work/permit.json
./run --room work/press install work/permit.json
./run --room work/press mount examples/mount.json
./run --room work/press print examples/print.json
./run --room work/press serve --port 23252
```

`GET /routes` 列出入口，`POST /print` 和 `POST /shim` 使用对应 JSON 示例。`GET /meter/celadon/right` 读印台实际容差，`GET /receipt/celadon/first` 读原回执。

[数据契约](docs/SPEC.md)和[工程结构](docs/DESIGN.md)记录读数来源、纸窗、垫片与历史。

## 可选 Docker Compose

```sh
docker compose up -d --build
docker compose logs app
docker compose down
```

单容器默认仅绑定本机 23252。印台是本地模拟装置，账本用 SQLite。
