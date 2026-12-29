企业图片放置目录：文件名 = 证券代码 + 扩展名（如 300769.SZ.png / 301358.SZ.jpg）。
放入后，在 data/companies.json 对应企业加一行：
  "overview_image": "/company-images/<文件名>"
即可在企业详情页「企业概况」中显示（无图时自动显示首字占位块）。
