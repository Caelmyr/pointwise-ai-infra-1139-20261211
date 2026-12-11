# 样片、底版与印台记录

- `form` 接收 `id, witnesses, bands, windows`。`witnesses` 是有名字的校验片，`bands` 是待判定的闭容差带。每窗有固定的 `ceiling`、允许的 `shims`，以及与校验读数独立的 `standard` 和 `trial` 设备料量序列。
- `receive` 接收 `delivery, readings`。每行报告 `piece, head, strip, revision, read, visible`。遮挡行可省实测值。同校验片两头的当前读数须来源不同。重复页、重复物理读数、较旧修订不改变有效证据，同最高修订冲突需补证。
- 便携许可 `glaze-1` 内有设计、证据摘要、允许范围、采用方式与内容指纹。签发后即使校验片又有新修订也保留原件。部署端无需取用原始校验数据库。
- `mount` 的 `shims` 对纸窗一一安装。更换垫片会改变工作容差，只能操作未印窗口。重复装纸只认可同样的初始配置。
- `print` 请求记录 `form, ref, windows, joined`。合印是一次同底版印刷，分印按片计次。`shim` 请求记录 `form, ref, window, shim`。相同请求号重送取得原结果，不同动作共用请求号域。
- 已用掉的窗不能再印。同一请求有不合格项时保留操作证据。CLI 无效输入返回 2，HTTP 无效输入返回 422，业务挂起属于正常回执。实测耗用用分数字符串报告。`removed` 是各工位擦除厚度之和，`wear` 是同次压印中每个工位擦除厚度平方的和。
