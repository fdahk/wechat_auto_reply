方案一：WeChatFerry (wcferry) - Hook注入方案 
原理：通过DLL注入PC版微信客户端，Hook消息收发函数
优点：
性能最佳，消息实时性高（毫秒级响应）
功能完整，支持收发文字、图片、文件等
稳定性较好，社区活跃维护
Python接口简洁，易于开发
缺点：
仅支持Windows系统
需要指定版本的微信客户端（通常是稳定的旧版本）
存在封号风险（低，但需谨慎使用频率）

方案二：ntchat - 注入方案
原理：类似wcferry，基于PC微信注入
优点：
接口设计友好
性能优秀
缺点：
维护频率不如wcferry
需要指定微信版本
仅Windows

方案三：UI自动化 (uiautomation + 截图OCR)
Optical Character Recognition（光学字符识别），把图片中的文字转成文本
原理：模拟人工操作，通过UI控件识别或OCR读取消息
优点：
风险最低，几乎不会封号
跨平台可行（Windows用uiautomation，Mac用AppleScript/pyautogui）
缺点：
性能差，需要轮询检测新消息
实现复杂，OCR识别有误差
微信需要保持前台/可见状态

方案四：ADB + 手机微信
Android Debug Bridge（安卓调试桥），通过USB/WiFi连接电脑和安卓手机，执行命令、传输文件、截图等
原理：通过ADB控制Android手机的微信App
优点：
使用真实手机，风险较低
可以7x24运行
缺点：
需要额外硬件（安卓手机）
性能一般，需要截图+OCR
实现复杂度高
