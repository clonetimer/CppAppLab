"""S3 design exercise and its matching C++17 interface and UML handoff."""
from __future__ import annotations


OPTIONS = {
    "view": ("TaskService", "ITaskStore", "MemoryStore"),
    "service": ("ITaskStore", "MemoryStore", "TaskView"),
    "implementation": ("ITaskStore", "TaskService", "TaskView"),
    "contract": ("bool", "void", "print"),
    "invalid": ("reject", "write", "accept"),
}

# Each lesson prompt has an incomplete state and a distinct explanation per choice.
_COMMENTS = {
    "view": {
        "": "从提交标题开始，找出哪个对象知道何时允许新增任务。",
        "TaskService": "界面只提交标题并展示结果。命令行和窗口都能复用同一个新增入口。",
        "ITaskStore": "直接调用存储接口会绕过标题校验。先让负责新增规则的对象处理输入。",
        "MemoryStore": "界面若直接操作内存列表，改用数据库时也要改界面。请找出与存储方式无关的新增入口。",
    },
    "service": {
        "": "假设明天要更换存储方式，服务应当依赖哪个长期不变的约定？",
        "ITaskStore": "服务依赖保存接口，构造时可以传入内存实现或其他实现。",
        "MemoryStore": "直接依赖内存列表会把实现写进业务层。请找出内存和数据库都能遵循的接口。",
        "TaskView": "界面负责显示结果。请将写入请求交给声明了 save 的接口。",
    },
    "implementation": {
        "": "找出 MemoryStore 重写的 save 方法最初在哪个接口中声明。",
        "ITaskStore": "MemoryStore 实现保存契约。类图的空心三角指向接口。",
        "TaskService": "服务决定何时保存，内存实现负责怎样保存。请将实现关系连向保存契约。",
        "TaskView": "存储实现无需处理输入或显示结果。请选定义保存行为的接口。",
    },
    "contract": {
        "": "磁盘写入失败时，调用者怎样知道这次保存没有成功？",
        "bool": "save 返回成功或失败，服务据此区分 Added 和 StorageError。",
        "void": "本课采用返回值报告写入结果。void 无法传回结果，请选能区分两种状态的返回类型。",
        "print": "打印标题没有告诉调用者保存是否成功。请让 save 返回可判断的结果，交给界面显示。",
    },
    "invalid": {
        "": "沿着空白标题的路径走一遍，想想存储层应该收到几次调用。",
        "reject": "服务先校验标题，遇到空白时返回 InvalidTitle，存储调用次数为 0。",
        "write": "先写再提示仍会留下无效任务。请把校验移到调用 save 之前，并在失败时立即返回。",
        "accept": "只含空格或制表符的标题违反 S1 的要求。请复用 S2 的 valid_title 拒绝这次新增。",
    },
}


def feedback(answers: dict) -> list[dict]:
    """Give targeted guidance even for a partial draft, in lesson order."""
    result = []
    for field, options in OPTIONS.items():
        choice = answers.get(field)
        if choice not in options:
            choice = ""
        result.append({"field": field, "ok": choice == options[0], "message": _COMMENTS[field][choice]})
    return result


HEADER = """#pragma once

#include <string>
#include <vector>

enum class AddResult { Added, InvalidTitle, StorageError };

class ITaskStore {
public:
    virtual ~ITaskStore() = default;
    virtual bool save(const std::string& title) = 0;
};

class TaskService {
public:
    explicit TaskService(ITaskStore& store);
    AddResult add(const std::string& title);

private:
    ITaskStore& store_;
};

class MemoryStore final : public ITaskStore {
public:
    bool save(const std::string& title) override;
    const std::vector<std::string>& titles() const;

private:
    std::vector<std::string> titles_;
};
"""


DOCUMENT = """# S3 · 任务新增的模块与接口

输入“归还图书”后，界面什么时候可以显示“已添加”？只有标题有效且存储确认写入成功时。这个条件决定了模块之间需要交换哪些信息。

## 从 S2 的 main 拆出职责

| 对象 | 负责的事 | 判断设计是否合适的方法 |
| --- | --- | --- |
| TaskView | 读取标题，调用服务，按结果显示提示 | 将命令行换成窗口时无需改写校验规则 |
| TaskService | 调用 valid_title，决定是否写入，将保存结果转换为 AddResult | 不启动界面也能验证新增规则 |
| ITaskStore | 约定如何保存标题和报告写入结果 | 调用方无需了解数据保存在内存还是数据库 |
| MemoryStore | 实现保存接口，用列表记录标题 | 测试可以通过只读的 titles() 查看实际内容 |

## 类图

```mermaid
classDiagram
    class TaskView
    class TaskService {
        -ITaskStore& store_
        +add(title) AddResult
    }
    class ITaskStore {
        <<interface>>
        +save(title) bool
    }
    class MemoryStore {
        -vector~string~ titles_
        +save(title) bool
        +titles() vector~string~
    }
    TaskView ..> TaskService : add
    TaskService --> ITaskStore : store_
    ITaskStore <|.. MemoryStore
```

虚线箭头表示界面使用服务。实线箭头表示服务持有存储接口的引用。带空心三角的虚线表示实现关系，三角指向接口。类型和引用限定以 [C++ 头文件](../include/task_design.hpp) 为准。

启动应用时先创建存储对象，再把它传给服务的构造函数。服务借用这个对象，存储对象必须比服务活得更久。返回的标题列表也是只读引用，请在存储对象仍然存在时使用。

## 三条执行路径

```mermaid
sequenceDiagram
    participant V as TaskView
    participant S as TaskService
    participant R as ITaskStore
    V->>S: add(title)
    S->>S: valid_title(title)
    alt 空白标题
        S-->>V: InvalidTitle
    else 标题有效
        S->>R: save(title)
        alt 保存成功
            R-->>S: true
            S-->>V: Added
        else 保存失败
            R-->>S: false
            S-->>V: StorageError
        end
    end
```

| 输入与条件 | save 调用次数 | 服务返回值 | 用户可观察到的结果 |
| --- | --- | --- | --- |
| 标题为“归还图书”，写入成功 | 1 | Added | 提示已添加，列表新增这一条 |
| 空字符串或只含空格、制表符 | 0 | InvalidTitle | 提示填写有效标题，列表不变 |
| 标题有效，存储拒绝写入 | 1 | StorageError | 提示保存失败，保留输入供重试，列表不变 |

约定 save 返回 false 时不留下部分写入。界面不能把写入失败显示成成功，也不应将有效标题误报为空白。内存列表仅供本次运行使用，重启后仍可查看的需求留到 S7 验证。

## S4 实现练习

1. 保留 S2 的 task.hpp 和 task.cpp，复用 valid_title。为 task_design.hpp 中的声明补充实现，并将实现文件加入 CMake 目标。
2. 先创建 MemoryStore，再构造 TaskService。让 main 充当 TaskView，依据服务返回的三种结果显示提示。
3. 新增一个实现 ITaskStore 的测试对象，记录收到的标题与调用次数，并让 save 固定返回 false。把它传给同一个服务类，按上表逐项验证。
4. 尝试更换存储实现，检查是否只需修改创建对象的位置。若还要改写新增规则，回到类图检查服务依赖的类型。

本课交付接口声明和设计说明。S2 的可执行程序仍按原有逻辑运行。TaskView 是图中的界面角色，S3 尚未引入图形库。
"""
