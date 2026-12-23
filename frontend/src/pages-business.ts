// Concise business descriptions for the starter companies. Each links to its SEC annual report.
type Fields = [string,string,string,string,string,string,string,string,string];
export const businesses:Record<string,[Fields,Fields]>={
  MSFT:[[
    "Microsoft sells software, cloud capacity and devices to organizations and consumers.",
    "Windows|Microsoft 365|Dynamics|Surface|Xbox","Azure|GitHub|LinkedIn|Copilot|Game Pass",
    "Cloud subscriptions and usage|Software licenses|Device and game sales|Advertising",
    "Enterprises and public agencies|Small businesses and schools|Consumers and developers",
    "Direct sales and online stores|Resellers and service partners|PC manufacturers",
    "Scale of cloud infrastructure|Integration across business software|Developer ecosystem",
    "AI tools and agents|Cloud infrastructure and security|Gaming subscriptions",
    "Data center capacity and power|Chips and contract manufacturers|Third-party content and licenses"
  ],[
    "微软向企业和个人销售软件、云计算服务及设备。","Windows|Microsoft 365|Dynamics|Surface|Xbox","Azure|GitHub|LinkedIn|Copilot|Game Pass",
    "云订阅与按量收费|软件许可|硬件和游戏销售|广告","大型企业和公共机构|中小企业与学校|消费者和开发者","直销与网店|经销商与服务伙伴|电脑制造商",
    "云基础设施规模|企业软件集成|开发者生态","人工智能工具和智能体|云基础设施与安全|游戏订阅","数据中心容量及电力|芯片和代工厂|第三方内容和授权"
  ]],
  AAPL:[[
    "Apple sells devices and services built around its operating systems.",
    "iPhone|Mac|iPad|Apple Watch|AirPods","App Store|iCloud|AppleCare|Apple Music|Apple Pay",
    "Hardware sales|Subscriptions|Distribution and licensing fees","Consumers|Businesses|Education and government",
    "Retail and online stores|Mobile carriers|Resellers","Integrated hardware and software|Installed device base|Brand and retail distribution",
    "New devices and features|Digital services","Component suppliers|Contract manufacturing|App developers"
  ],[
    "苹果围绕自有操作系统销售硬件与服务。","iPhone|Mac|iPad|Apple Watch|AirPods","App Store|iCloud|AppleCare|Apple Music|Apple Pay",
    "硬件销售|订阅收入|分销及许可费","个人消费者|企业|教育与政府机构","零售店和网店|电信运营商|经销商","软硬件集成|存量设备用户|品牌与零售网络",
    "新设备及功能|数字服务","零部件供应|外包生产|应用开发者"
  ]],
  NVDA:[[
    "NVIDIA develops accelerated computing platforms for data centers, graphics and other applications.",
    "GPUs|Networking|Systems on a chip","CUDA|Enterprise AI software|GeForce NOW",
    "Chip and system sales|Networking equipment|Software licenses","Cloud providers|Server and PC makers|Developers and gamers",
    "Direct sales|System partners|Distributors","Hardware and software integration|CUDA ecosystem","AI computing and networking|Robotics and automotive",
    "Foundry capacity|Advanced packaging and memory|Export approvals"
  ],[
    "英伟达为数据中心、图形等领域开发加速计算平台。","GPU|网络设备|片上系统","CUDA|企业人工智能软件|GeForce NOW",
    "芯片及系统销售|网络设备|软件许可","云服务商|服务器与电脑厂商|开发者及玩家","直销|系统合作伙伴|分销商",
    "软硬件集成|CUDA 生态","人工智能算力与网络|机器人与汽车","晶圆代工产能|先进封装和内存|出口许可"
  ]],
  CHTR:[[
    "Charter provides broadband and communications services through Spectrum.",
    "Internet|Video|Mobile|Voice","Enterprise connectivity|Advertising",
    "Recurring service fees|Mobile plans and devices|Advertising sales","Households|Small businesses|Enterprises",
    "Direct sales|Spectrum stores|Online channels","Cable network footprint|Bundled services","Network upgrades|Mobile and broadband bundles",
    "Video programming contracts|Wireless network access|Network investment"
  ],[
    "Charter 通过 Spectrum 提供宽带与通信服务。","互联网|视频|移动通信|语音","企业连接|广告",
    "定期服务费|移动套餐和设备|广告收入","家庭|中小企业|大型企业","直销|Spectrum 门店|线上渠道","有线网络覆盖|组合服务",
    "网络升级|移动与宽带套餐","视频内容合同|无线网络接入|网络投资"
  ]],
  TSLA:[[
    "Tesla manufactures electric vehicles and energy storage systems.",
    "Model 3|Model Y|Cybertruck|Megapack|Powerwall","Charging|Vehicle servicing|Software",
    "Vehicle sales and leasing|Energy systems|Services and credits","Drivers|Utilities|Businesses and homeowners",
    "Online orders|Company stores|Project sales","Manufacturing integration|Charging network","Vehicle autonomy|Storage deployments",
    "Battery supply and materials|Manufacturing capacity|Regulation"
  ],[
    "特斯拉生产电动汽车和储能系统。","Model 3|Model Y|Cybertruck|Megapack|Powerwall","充电|车辆维修|软件",
    "汽车销售和租赁|能源系统|服务与积分","车主|公用事业公司|企业和家庭","线上订购|直营店|项目销售","制造一体化|充电网络",
    "自动驾驶|储能部署","电池和原材料供应|生产能力|监管"
  ]],
  AMZN:[[
    "Amazon operates online stores, a marketplace, advertising services and AWS.",
    "Retail goods|Kindle|Echo","AWS|Prime|Fulfillment|Advertising",
    "Retail sales|Seller and subscription fees|Cloud usage and advertising","Shoppers|Merchants|Businesses and public agencies",
    "Websites and apps|Physical stores|Direct cloud sales","Fulfillment network|Marketplace scale|Cloud infrastructure",
    "AWS and AI|Delivery speed|Advertising","Logistics and labor|Data center capacity|Third-party sellers"
  ],[
    "亚马逊经营网上零售、第三方市场、广告及 AWS。","零售商品|Kindle|Echo","AWS|Prime|仓储配送|广告",
    "商品销售|卖家与订阅费用|云服务和广告","消费者|商户|企业与公共机构","网站和应用|实体店|云服务直销",
    "履约网络|市场规模|云基础设施","AWS 与人工智能|配送提速|广告","物流与劳动力|数据中心产能|第三方卖家"
  ]],
  GOOGL:[[
    "Alphabet operates Google services, cloud infrastructure and other technology businesses.",
    "Search|Android|Chrome|Pixel","YouTube|Google Cloud|Workspace|Gemini","Advertising|Cloud consumption|Subscriptions and devices",
    "Advertisers|Consumers|Businesses","Web and mobile apps|Device partners|Enterprise sales","Search distribution|Developer ecosystem",
    "AI products|Cloud services","Computing capacity|Distribution agreements|Privacy regulation"
  ],[
    "Alphabet 经营谷歌服务、云基础设施及其他技术业务。","搜索|Android|Chrome|Pixel","YouTube|Google Cloud|Workspace|Gemini",
    "广告|云用量收费|订阅和设备","广告商|消费者|企业","网站与应用|设备合作方|企业直销","搜索分发|开发者生态",
    "人工智能产品|云服务","计算能力|分销协议|隐私监管"
  ]],
  META:[[
    "Meta sells advertising across its social platforms and develops immersive devices.",
    "Quest|Smart glasses","Facebook|Instagram|WhatsApp|Messenger","Advertising|Devices and software","Advertisers|People and creators|Businesses",
    "Mobile and web apps|Advertising tools|Retail partners","Social networks|Ad delivery infrastructure","AI recommendations|Business messaging|Wearables",
    "Mobile platforms|Data centers|Privacy regulation"
  ],[
    "Meta 在社交平台销售广告并开发沉浸式设备。","Quest|智能眼镜","Facebook|Instagram|WhatsApp|Messenger","广告|设备与软件","广告主|个人和创作者|企业",
    "移动应用与网站|广告工具|零售伙伴","社交网络|广告投放设施","人工智能推荐|商业消息|可穿戴设备","移动平台|数据中心|隐私监管"
  ]]
};
businesses.GOOG=businesses.GOOGL;
