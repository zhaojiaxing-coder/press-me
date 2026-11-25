# Kemu4 Exam

<p align="center">
  <b>答错一题，当场把对应考点讲清楚。</b><br/>
  <sub>科目四（C1）本地模拟考试 · 固定 50 题组卷 → 单题作答 → 错题即学</sub>
</p>

<p align="center">
  <a href="https://gitee.com/have-a-cup-of-java11/kemu4-exam"><img src="https://gitee.com/have-a-cup-of-java11/kemu4-exam/badge/star.svg?theme=dark" alt="Gitee Star"></a>
  <a href="https://gitee.com/have-a-cup-of-java11/kemu4-exam"><img src="https://gitee.com/have-a-cup-of-java11/kemu4-exam/badge/fork.svg?theme=dark" alt="Gitee Fork"></a>
  <br/>
  <img src="https://img.shields.io/badge/HTML5--blueviolet?style=flat-square&logo=html5&logoColor=white" alt="HTML5">
  <img src="https://img.shields.io/badge/CSS3--1572B6?style=flat-square&logo=css3&logoColor=white" alt="CSS3">
  <img src="https://img.shields.io/badge/JavaScript--F7DF1E?style=flat-square&logo=javascript&logoColor=white" alt="JavaScript">
  <img src="https://img.shields.io/badge/localStorage--4B5563?style=flat-square" alt="localStorage">
  <img src="https://img.shields.io/badge/No%20Build--2F855A?style=flat-square" alt="No%20Build">
</p>

<p align="center">
  <sub><code>1358 题题库</code> · <code>7 类考点</code> · <code>50 题/组</code> · <code>0 依赖</code></sub>
</p>

---

## 流程

```mermaid
flowchart LR
  A["开始模考"] --> B["组卷<br/>20 判断 · 20 单选 · 10 多选"]
  B --> C["单题作答"]
  C --> D["点选即判（多选点「下一题」截止）"]
  D -->|答对| E["自动下一题"]
  D -->|答错| F["原地展开该题专属考点 + 解题思路"]
  F --> E
  E -->|50 题完成| G["交卷评分<br/>满分 100 · 90 分合格"]
  G --> H["成绩报告 + 错题入本"]
```

---

## 功能

- **模拟考试**：固定 1 组 50 题，单题显示，支持答题卡跳转、倒计时、交卷评分和成绩报告。
- **答错即学**：判断/单选点选后立即判分并锁定，多选点「下一题」时统一判分；答错时原地显示对应考点，答对时自动进入下一题。
- **考点学习**：按 7 个考点章节查看知识点和代表题，用于集中补薄弱项。
- **专项练习**：只按题型练习——判断题、单选题、多选题。
- **错题本**：练习或考试答错的题自动收入，可集中复习、练习全部错题或清空。
- **学习统计**：本机记录累计答题、正确率、分类正确率与模考历史。
- **护眼深色界面**：低刺激深灰蓝背景、清晰正文与语义色反馈，支持桌面和移动端。

## 考试规则

| 项目 | 规则 |
| --- | --- |
| 每组题量 | 50 题 |
| 题型构成 | 判断题 20 道、单选题 20 道、多选题 10 道 |
| 建议用时 | 30 分钟 |
| 评分方式 | 每题 2 分，满分 100 分，90 分合格 |
| 作答方式 | 单题显示；判断/单选点选即判，多选点「下一题」时截止判分 |
| 答对处理 | 自动进入下一题 |
| 答错处理 | 停在原题，展开对应考点学习 |
| 交卷处理 | 未作答题按答错计算 |
| 多选判定 | 选项需完全匹配，顺序无关；漏选、错选均判错 |

实际考试规则、预约要求和合格标准可能调整，请以当地交管部门公告或预约页面为准。

## 运行

无需安装依赖，也无需构建。

推荐用本地 HTTP 服务运行：

```bash
cd kemu4-exam
python3 -m http.server 8000
```

然后打开：

```text
http://127.0.0.1:8000/
```

也可以直接用浏览器打开 `index.html`，但本地服务器方式对 localStorage 和题目视频更稳定。

停止服务：按 `Ctrl+C`。

## 项目结构

```text
kemu4-exam/
├── index.html          # 页面入口
├── css/
│   └── style.css       # 护眼深色主题与响应式布局
├── js/
│   ├── questions.js    # 题库 QUESTIONS 与考点 KNOWLEDGE
│   ├── knowledge-map.js # 1358 题逐题考点索引与解题步骤
│   ├── exam.js         # 组卷、判分等纯函数
│   └── app.js          # 路由、状态、答题流程与页面渲染
├── KNOWLEDGE_REVIEW.md # 逐题考点复核报告
└── assets/
    ├── images/         # 题目配图
    └── videos/         # 题目视频
```

当前题库共 1358 题：判断题 753 道、单选题 436 道、多选题 169 道；考点数据包含 7 个章节，另为每一道题建立了逐题考点与解题步骤，答错时直接展示该题专属讲解。

## 数据与隐私

- 题库、考点、图片和视频全部随仓库本地提供，运行时不需要后端服务。
- 学习记录保存在浏览器 `localStorage`，键名为 `km4_state_v1`。
- 不会上传答题记录，也不需要登录。
- 题库仅供本地学习练习使用，题目内容与考试要求请以官方资料为准。

## 修改指引

- 增加或修改题目与章节考点：编辑 `js/questions.js`。
- 修改某题的专属讲解或解题步骤：编辑 `js/knowledge-map.js` 对应题号，并同步 `KNOWLEDGE_REVIEW.md`。
- 调整组卷规则和评分规则：编辑 `js/exam.js` 中的 `PAPER_RULE`。
- 调整答题流程、导航或统计逻辑：编辑 `js/app.js`。
- 调整视觉样式：编辑 `css/style.css`。

仓库地址：<https://gitee.com/have-a-cup-of-java11/kemu4-exam>
