import type { Cited, Profile } from "./lib/research";

// Parallel text belongs to one row. A change of locale can never change
// which item is open, the order of the items or the number of cards.
type Pair = [en:string,zh:string];
type Row = [en:string,zh:string,detailEn:string,detailZh:string];
type Group = "revenue_model"|"customers"|"channels"|"moat"|"growth_focus"|"key_dependencies";
type Business = {tagline:Pair; products:Pair[]; services:Pair[]} & Record<Group,Row[]>;

const profiles:Record<string,Business>={
  MSFT:{
    tagline:["Microsoft earns revenue from cloud usage, software subscriptions and licenses worldwide.","微软是一家全球软件与云服务公司，主要通过订阅、云服务用量计费和软件授权获得收入。"],
    products:[
      ["Operating systems","操作系统"],
      ["Server apps","服务器应用"],
      ["Business software","业务应用软件"],
      ["Developer tools","开发工具"],
      ["Video games","视频游戏"],
      ["PCs and consoles","电脑与游戏主机"],
    ],
    services:[
      ["Cloud services","云服务"],
      ["AI services","人工智能服务"],
      ["Online advertising","在线广告"],
      ["Consulting and support","咨询与支持"],
      ["Game subscriptions","游戏订阅"],
      ["Professional networking","职业社交"],
    ],
    revenue_model:[
      ["Cloud subscriptions and usage","云服务订阅与按量计费","Microsoft 365 subscribers pay for access over time. Azure customers also pay for computing, storage and other resources as they use them.","Microsoft 365 用户按订阅期付费，Azure 客户也可以按实际使用的算力、存储等资源付费。"],
      ["On-premises software licenses","本地软件授权","For a distinct on-premises license, Microsoft generally recognizes revenue when the software becomes available. Support is recognized over the service period.","可单独区分的本地软件授权通常在软件可供使用时确认收入。配套支持服务则在服务期内分期确认。"],
      ["Devices and OEM licenses","硬件与原厂预装授权","Surface and Xbox generate hardware sales. PC makers pay Microsoft to preinstall Windows on the devices they ship.","Surface 和 Xbox 带来硬件销售收入。电脑厂商为出厂设备预装 Windows 并支付授权费。"],
      ["Search and advertising","搜索与广告","Advertisers pay for impressions or actions such as clicks on Bing and other advertising properties.","广告主为必应等平台的广告展示或点击等行为付费。"],
    ],
    customers:[
      ["Multinationals and public agencies","大型跨国企业与公共部门","Large organizations buy productivity software, cloud capacity, security and support under enterprise agreements.","大型机构通过企业协议采购办公软件、云资源、安全和技术支持服务。"],
      ["Small businesses and schools","中小企业与教育机构","Smaller firms and schools can buy subscriptions for individual users and manage access centrally.","中小企业和学校可以按用户订阅软件，并集中管理使用权限。"],
      ["Consumers and gamers","个人消费者与游戏玩家","Individuals buy PCs, apps, consoles and games, and can subscribe to Microsoft 365 or Game Pass.","个人用户购买电脑、应用、主机和游戏，也可订阅 Microsoft 365 或 Game Pass。"],
      ["Device manufacturers","设备制造商","Manufacturers license Windows for the computers they sell to consumers and businesses.","厂商为销售给个人和企业的电脑购买 Windows 授权。"],
    ],
    channels:[
      ["Direct and partner sales","直销与合作伙伴销售","Sales teams handle major accounts. Distributors, resellers and service partners also sell and deploy products.","销售团队直接服务大客户。分销商、经销商和服务伙伴也负责销售及部署。"],
      ["OEM preinstallation","原厂预装","A new computer can reach its buyer with Windows already installed under a manufacturer agreement.","电脑制造商通过授权协议在新机出厂前预装 Windows。"],
      ["Online stores and marketplaces","线上商店与数字市场","Customers can buy software and games online. The commercial marketplace also distributes partner applications.","用户可在线购买软件与游戏。商业应用市场也分销合作伙伴的应用。"],
      ["Volume licensing","批量授权","Organizations can license many seats under one agreement and purchase maintenance and upgrade rights.","机构可通过一份协议批量购买使用许可，并采购维护及升级权益。"],
    ],
    moat:[
      ["Cloud economies of scale","云服务规模经济","Sharing data centers across customers spreads the cost of servers and networks over more workloads.","多个客户共享数据中心，使服务器与网络成本由更多工作负载分摊。"],
      ["Integrated software and services","跨平台软件与服务集成","Windows, Microsoft 365 and Azure share administration, identity and application tools.","Windows、Microsoft 365 和 Azure 共享管理、身份认证与应用工具。"],
      ["AI, security and identity","智能安全与身份验证","Entra manages access while Defender monitors threats across endpoints, identities and cloud services.","Entra 管理访问权限，Defender 监测终端、身份系统和云服务面临的威胁。"],
      ["Hybrid cloud operations","混合云运营能力","Azure tools let organizations manage workloads across their own facilities and public cloud infrastructure.","Azure 工具可帮助机构同时管理自有机房和公有云中的工作负载。"],
    ],
    growth_focus:[
      ["Copilot and AI agents","Copilot 与人工智能体","Microsoft is integrating assistants and task-specific agents into productivity and development tools.","微软将智能助手和执行特定任务的智能体集成到办公与开发工具中。"],
      ["Security and identity management","安全与身份管理","Microsoft is connecting identity, access controls and threat detection across its products.","微软在不同产品之间整合身份验证、访问控制与威胁检测。"],
      ["Cloud adoption through Windows","通过 Windows 推动云服务使用","Windows users can access cloud desktops and online productivity services from their devices.","Windows 用户可从本地设备访问云桌面与在线办公服务。"],
      ["Games across devices","跨设备游戏与内容","Microsoft distributes games and subscriptions across consoles, PCs and supported cloud devices.","微软通过主机、电脑和支持云游戏的设备提供游戏与订阅服务。"],
    ],
    key_dependencies:[
      ["Contract manufacturers","第三方设备代工","Outside manufacturers assemble devices. Production interruptions can affect delivery schedules.","外部厂商负责组装设备。生产中断可能影响交付进度。"],
      ["Server and device components","服务器与设备关键零部件","Server and device production depends on processor, memory and other component suppliers.","服务器和终端设备的生产依赖处理器、存储器等零部件供应商。"],
      ["Data center sites, power and GPUs","数据中心用地、电力与图形处理器","Cloud expansion requires sites with power and network connections as well as computing accelerators.","扩建云基础设施需要有电力和网络接入的场地，也需要计算加速器。"],
      ["External software licenses","外部软件授权","Products incorporate licensed third-party technologies and open-source components with separate license terms.","产品使用第三方授权技术及开源组件，需要分别遵守相应许可条款。"],
    ],
  },
  AAPL:{
    tagline:["Apple designs, manufactures and sells devices and earns recurring revenue from services.","苹果设计、制造并销售个人电子设备，同时通过服务获得持续收入。"],
    products:[
      ["iPhone","iPhone"],
      ["Mac","Mac"],
      ["iPad","iPad"],
      ["Apple Watch","Apple Watch"],
      ["AirPods","AirPods"],
      ["Apple Vision Pro","Apple Vision Pro"],
      ["Apple TV","Apple TV"],
      ["HomePod","HomePod"],
    ],
    services:[
      ["Advertising","广告"],
      ["AppleCare","AppleCare"],
      ["Cloud services","云服务"],
      ["Digital content","数字内容"],
      ["Payments","支付服务"],
    ],
    revenue_model:[
      ["Device sales","硬件销售","Most device revenue is recognized when control of the product transfers to a customer or distributor.","大部分硬件收入在产品控制权转移给客户或经销商时确认。"],
      ["Content and subscriptions","数字内容与服务订阅","Customers pay for digital content and recurring access to services such as Apple Music and iCloud+.","用户可购买数字内容，也可持续订阅 Apple Music 和 iCloud+ 等服务。"],
      ["Services bundled with devices","硬件捆绑服务","Apple defers the portion of the purchase price allocated to certain future software upgrades and services.","分摊至部分未来软件升级及配套服务的售价会递延确认。"],
      ["App Store commissions","应用商店佣金","When Apple acts as an agent for a third-party app sale, it reports its commission as revenue.","苹果代理销售第三方应用时，将收取的佣金确认为收入。"],
    ],
    customers:[
      ["Consumers","消费者","Individuals purchase devices, accessories and subscriptions directly and through distribution partners.","个人用户通过苹果和分销伙伴购买设备、配件及订阅服务。"],
      ["Small and medium businesses","中小企业","Smaller businesses use Macs, iPhones and iPads for office and mobile work.","中小企业使用 Mac、iPhone 和 iPad 进行办公与移动作业。"],
      ["Education","教育机构","Schools and universities deploy devices and learning applications for students and staff.","学校和高校为师生部署终端设备和教学应用。"],
      ["Enterprise and government","大型企业与政府","Large organizations purchase and centrally manage fleets of employee devices.","大型机构批量采购员工设备并统一管理。"],
    ],
    channels:[
      ["Apple stores and online sales","直营零售与在线商店","Apple sells directly through stores, its website and the Apple Store app.","苹果通过直营门店、官网与 Apple Store 应用直接销售产品。"],
      ["Carriers and resellers","运营商与经销商","Mobile network operators and retailers distribute devices alongside service plans and other products.","移动运营商及零售商将设备与通信套餐或其他商品一同销售。"],
      ["Service platforms","服务平台","Built-in stores and apps distribute software, digital content and subscriptions to existing device users.","内置商店和应用向现有设备用户分发软件、数字内容和订阅服务。"],
    ],
    moat:[
      ["Integrated design","软硬件一体化设计","Apple develops operating systems, processors and hardware together so they can share features and services.","苹果协同开发操作系统、芯片与硬件，使设备可共享功能和服务。"],
      ["Apps and accessories","应用与配件生态","Third-party developers and accessory makers extend what customers can do with Apple devices.","第三方开发者和配件厂商扩展了苹果设备的使用场景。"],
      ["Intellectual property","知识产权组合","Patents, trademarks and copyrights protect elements of product design, software and branding.","专利、商标及版权保护部分产品设计、软件和品牌资产。"],
      ["Brand reputation","品牌声誉","Customers can evaluate devices in stores and obtain support from Apple and authorized providers.","用户可在门店体验设备，并向苹果及授权服务商寻求支持。"],
    ],
    growth_focus:[
      ["AI features and infrastructure","人工智能功能与基础设施建设","Apple is adding AI functions to its operating systems and building computing capacity to support them.","苹果正在为操作系统增加人工智能功能，并建设相应的算力基础设施。"],
      ["New markets for devices and services","拓展硬件与服务市场","Additional distribution channels and services can reach new buyers as well as existing device owners.","新增销售渠道和服务可覆盖新买家与现有设备用户。"],
      ["Research and product development","研发与产品迭代","New chips, software releases and device designs support successive generations of products.","新芯片、软件更新与设备设计支撑产品迭代。"],
    ],
    key_dependencies:[
      ["Custom components","定制元器件","Some customized parts are available from a single supplier, making alternatives harder to arrange quickly.","部分定制零件来自单一供应商，难以迅速找到替代来源。"],
      ["Chips and memory","先进芯片与存储器","Device production depends on foundry capacity and the availability of memory and other components.","设备生产依赖晶圆代工产能以及存储器等零件供应。"],
      ["Third-party cloud capacity","第三方云服务与算力","External providers supply some of the infrastructure used to deliver online services.","部分在线服务依赖外部厂商提供的基础设施。"],
      ["Licensed technology","第三方授权技术","Apple licenses third-party technology used in its devices and software, including communications technology.","苹果采用经第三方许可的技术，包括设备与软件中的通信技术。"],
    ],
  },
  NVDA:{
    tagline:["NVIDIA develops accelerated computing platforms for data centers, graphics and other applications.","英伟达为数据中心、图形等领域开发加速计算平台。"],
    products:[
      ["GPUs","GPU"],
      ["Networking","网络设备"],
      ["Systems on a chip","片上系统"],
    ],
    services:[
      ["CUDA","CUDA"],
      ["Enterprise AI software","企业人工智能软件"],
      ["GeForce NOW","GeForce NOW"],
    ],
    revenue_model:[
      ["Chip and system sales","芯片及系统销售","NVIDIA sells processors, boards and complete computing systems.","英伟达销售处理器、加速卡和整套计算系统。"],
      ["Networking equipment","网络设备","Switches and interconnects link servers in large computing clusters.","交换机和互连设备用于连接大型计算集群中的服务器。"],
      ["Software licenses","软件许可","Enterprise software includes licenses for AI tools and support.","企业软件收入包括人工智能工具授权与支持服务。"],
    ],
    customers:[
      ["Cloud providers","云服务商","Cloud platforms deploy accelerators to offer computing capacity to customers.","云平台部署加速器，向客户提供算力。"],
      ["Server and PC makers","服务器与电脑厂商","Manufacturers integrate processors and graphics cards into servers and PCs.","制造商将处理器和显卡集成到服务器及个人电脑。"],
      ["Developers and gamers","开发者及玩家","Developers use CUDA tools, while gamers use GeForce graphics products.","开发者使用 CUDA 工具，玩家使用 GeForce 显卡产品。"],
    ],
    channels:[
      ["Direct sales","直销","Large customers can order computing platforms directly.","大型客户可直接订购计算平台。"],
      ["System partners","系统合作伙伴","Partners build and supply servers based on NVIDIA designs.","合作伙伴按英伟达的设计制造并供应服务器。"],
      ["Distributors","分销商","Distributors supply components and boards to regional resellers.","分销商向区域经销商供应零部件与板卡。"],
    ],
    moat:[
      ["Hardware and software integration","软硬件集成","Processors, networking and software libraries are designed to run together.","处理器、网络与软件库协同设计。"],
      ["CUDA ecosystem","CUDA 生态","CUDA provides libraries and development tools for GPU applications.","CUDA 为图形处理器应用提供软件库和开发工具。"],
    ],
    growth_focus:[
      ["AI computing and networking","人工智能算力与网络","New platforms combine accelerators and networking for training and inference.","新平台整合加速器与网络，用于训练和推理。"],
      ["Robotics and automotive","机器人与汽车","Simulation and vehicle computing tools support robotics and driving applications.","仿真和车载计算工具支持机器人与驾驶应用。"],
    ],
    key_dependencies:[
      ["Foundry capacity","晶圆代工产能","External foundries manufacture NVIDIA chips.","英伟达芯片由外部晶圆厂制造。"],
      ["Advanced packaging and memory","先进封装和内存","Accelerators depend on advanced packaging and high-bandwidth memory.","加速器需要先进封装和高带宽存储器。"],
      ["Export approvals","出口许可","Export controls may limit the markets where some products can be sold.","出口管制可能限制部分产品的销售市场。"],
    ],
  },
  CHTR:{
    tagline:["Charter provides broadband and communications services through Spectrum.","Charter 通过 Spectrum 提供宽带与通信服务。"],
    products:[
      ["Internet","互联网"],
      ["Video","视频"],
      ["Mobile","移动通信"],
      ["Voice","语音"],
    ],
    services:[
      ["Enterprise connectivity","企业连接"],
      ["Advertising","广告"],
    ],
    revenue_model:[
      ["Recurring service fees","定期服务费","Customers generally pay monthly for broadband and video services.","客户通常按月支付宽带和视频服务费。"],
      ["Mobile plans and devices","移动套餐和设备","Mobile revenue includes service plans and handset sales.","移动业务收入包括通信套餐和手机销售。"],
      ["Advertising sales","广告收入","Charter sells advertising space on its video platforms.","公司在视频平台出售广告位。"],
    ],
    customers:[
      ["Households","家庭","Residential customers buy internet, video and mobile packages.","家庭客户选购宽带、视频和移动通信套餐。"],
      ["Small businesses","中小企业","Small firms purchase broadband and voice services.","小型企业购买宽带和语音服务。"],
      ["Enterprises","大型企业","Large organizations use managed networking and dedicated connections.","大型机构使用托管网络和专线服务。"],
    ],
    channels:[
      ["Direct sales","直销","Sales teams help customers choose service packages.","销售团队协助客户选择套餐。"],
      ["Spectrum stores","Spectrum 门店","Physical stores handle equipment pickup and customer service.","实体门店负责设备领取和客户服务。"],
      ["Online channels","线上渠道","Subscribers can order and manage services online.","订户可在线订购和管理服务。"],
    ],
    moat:[
      ["Cable network footprint","有线网络覆盖","The existing cable network reaches homes and businesses in served areas.","现有有线网络覆盖服务区内的家庭和企业。"],
      ["Bundled services","组合服务","A customer can combine internet, video and mobile on one account.","用户可在一个账户下组合宽带、视频和移动服务。"],
    ],
    growth_focus:[
      ["Network upgrades","网络升级","Network upgrades add capacity and improve upload speeds.","网络升级提高容量和上传速度。"],
      ["Mobile and broadband bundles","移动与宽带套餐","Charter markets mobile subscriptions to broadband customers.","公司向宽带用户推广移动套餐。"],
    ],
    key_dependencies:[
      ["Video programming contracts","视频内容合同","Video offerings depend on agreements with content owners.","视频业务依赖与内容权利人的协议。"],
      ["Wireless network access","无线网络接入","Mobile service uses a combination of partner networks and Wi-Fi.","移动服务结合合作伙伴网络与无线局域网。"],
      ["Network investment","网络投资","Extending connections and upgrading equipment require capital spending.","扩大网络覆盖并升级设备需要资本投入。"],
    ],
  },
  TSLA:{
    tagline:["Tesla manufactures electric vehicles and energy storage systems.","特斯拉生产电动汽车和储能系统。"],
    products:[
      ["Model 3","Model 3"],
      ["Model Y","Model Y"],
      ["Cybertruck","Cybertruck"],
      ["Megapack","Megapack"],
      ["Powerwall","Powerwall"],
    ],
    services:[
      ["Charging","充电"],
      ["Vehicle servicing","车辆维修"],
      ["Software","软件"],
    ],
    revenue_model:[
      ["Vehicle sales and leasing","汽车销售和租赁","Buyers can purchase vehicles outright or lease them for a fixed term.","买家可直接购车或按约定期限租赁。"],
      ["Energy systems","能源系统","Energy revenue includes stationary storage and solar products.","能源收入包括固定式储能与光伏产品。"],
      ["Services and credits","服务与积分","Service work and the sale of regulatory credits generate additional revenue.","车辆服务和监管积分销售带来额外收入。"],
    ],
    customers:[
      ["Drivers","车主","Individuals purchase cars and use charging and maintenance services.","个人用户购买汽车并使用充电与维护服务。"],
      ["Utilities","公用事业公司","Grid operators deploy large storage systems such as Megapack.","电网运营商部署 Megapack 等大型储能系统。"],
      ["Businesses and homeowners","企业和家庭","Commercial sites and homes use solar panels and batteries.","商业场所和住宅使用光伏板与电池。"],
    ],
    channels:[
      ["Online orders","线上订购","Customers can configure vehicles and place orders online.","用户可在线配置车辆并下单。"],
      ["Company stores","直营店","Company locations provide demonstrations and delivery support.","直营网点提供试驾与交付支持。"],
      ["Project sales","项目销售","Energy teams work with customers on storage installations.","能源业务团队与客户合作实施储能项目。"],
    ],
    moat:[
      ["Manufacturing integration","制造一体化","Tesla combines vehicle assembly, battery systems and software development.","特斯拉整合汽车组装、电池系统与软件开发。"],
      ["Charging network","充电网络","Supercharger locations support longer trips and regular charging.","超级充电站支持长途旅行与日常充电。"],
    ],
    growth_focus:[
      ["Vehicle autonomy","自动驾驶","Tesla develops driver assistance software and related computing hardware.","特斯拉研发辅助驾驶软件及相关计算硬件。"],
      ["Storage deployments","储能部署","Powerwall and Megapack serve residential and utility storage markets.","Powerwall 与 Megapack 分别服务家庭和电网储能市场。"],
    ],
    key_dependencies:[
      ["Battery supply and materials","电池和原材料供应","Cell production depends on raw materials and battery suppliers.","电芯生产依赖原材料及电池供应商。"],
      ["Manufacturing capacity","生产能力","Vehicle and storage deliveries depend on factory output.","汽车和储能产品的交付取决于工厂产量。"],
      ["Regulation","监管","Safety rules and incentives vary across markets.","各市场的安全规定与激励政策有所不同。"],
    ],
  },
  AMZN:{
    tagline:["Amazon operates online stores, a marketplace, advertising services and AWS.","亚马逊经营网上零售、第三方市场、广告及 AWS。"],
    products:[
      ["Retail goods","零售商品"],
      ["Kindle","Kindle"],
      ["Echo","Echo"],
    ],
    services:[
      ["AWS","AWS"],
      ["Prime","Prime"],
      ["Fulfillment","仓储配送"],
      ["Advertising","广告"],
    ],
    revenue_model:[
      ["Retail sales","商品销售","Amazon buys inventory and sells goods through its own stores.","亚马逊采购库存并通过自营商店销售商品。"],
      ["Seller and subscription fees","卖家与订阅费用","Sellers pay for marketplace services and members pay for Prime.","卖家为平台服务付费，会员为 Prime 订阅付费。"],
      ["Cloud usage and advertising","云服务和广告","AWS bills for cloud resources. Advertisers pay to reach shoppers.","AWS 按云资源使用情况收费，广告主付费触达购物用户。"],
    ],
    customers:[
      ["Shoppers","消费者","Consumers buy products and subscribe to membership services.","消费者购买商品并订阅会员服务。"],
      ["Merchants","商户","Independent sellers list goods and can use Amazon logistics.","独立商户在平台上架商品，也可使用亚马逊物流。"],
      ["Businesses and public agencies","企业与公共机构","Organizations use AWS computing, storage and database services.","机构使用 AWS 计算、存储和数据库服务。"],
    ],
    channels:[
      ["Websites and apps","网站和应用","Customers search and buy through Amazon websites and mobile apps.","顾客通过网站和移动应用搜索及购买商品。"],
      ["Physical stores","实体店","Physical retail includes Whole Foods Market grocery stores.","实体零售包括全食超市。"],
      ["Direct cloud sales","云服务直销","AWS sales teams work with organizations deploying cloud applications.","AWS 销售团队为部署云应用的机构提供支持。"],
    ],
    moat:[
      ["Fulfillment network","履约网络","Warehouses and delivery stations connect inventory with local buyers.","仓库和配送站将库存商品送达当地买家。"],
      ["Marketplace scale","市场规模","A large base of sellers expands product selection for customers.","大量商户为客户提供丰富的商品选择。"],
      ["Cloud infrastructure","云基础设施","AWS operates data centers across multiple regions.","AWS 在多个地区运营数据中心。"],
    ],
    growth_focus:[
      ["AWS and AI","AWS 与人工智能","AWS offers computing infrastructure and tools for AI applications.","AWS 提供人工智能应用的计算基础设施和工具。"],
      ["Delivery speed","配送提速","Regional inventory placement can shorten delivery distances.","区域化库存布局有助于缩短配送距离。"],
      ["Advertising","广告","Sponsored listings connect merchants with customers searching for products.","推广商品位让商家触达搜索相关产品的顾客。"],
    ],
    key_dependencies:[
      ["Logistics and labor","物流与劳动力","Fulfillment relies on staffing, transport and warehouse capacity.","订单履约依赖人员、运输与仓储能力。"],
      ["Data center capacity","数据中心产能","Cloud services require power, servers and data center space.","云服务需要电力、服务器和数据中心空间。"],
      ["Third-party sellers","第三方卖家","Marketplace selection depends on merchants and their inventory.","平台商品种类取决于商户及其库存。"],
    ],
  },
  GOOGL:{
    tagline:["Alphabet operates Google services, cloud infrastructure and other technology businesses.","Alphabet 经营谷歌服务、云基础设施及其他技术业务。"],
    products:[
      ["Search","搜索"],
      ["Android","Android"],
      ["Chrome","Chrome"],
      ["Pixel","Pixel"],
    ],
    services:[
      ["YouTube","YouTube"],
      ["Google Cloud","Google Cloud"],
      ["Workspace","Workspace"],
      ["Gemini","Gemini"],
    ],
    revenue_model:[
      ["Advertising","广告","Advertisers buy placements on Search, YouTube and partner sites.","广告主在谷歌搜索、YouTube 和合作网站购买广告位。"],
      ["Cloud consumption","云用量收费","Customers pay for computing, storage and other cloud services.","客户为计算、存储及其他云服务付费。"],
      ["Subscriptions and devices","订阅和设备","Revenue also comes from subscriptions and hardware such as Pixel.","订阅服务和 Pixel 等硬件也贡献收入。"],
    ],
    customers:[
      ["Advertisers","广告商","Businesses use Google Ads to reach prospective customers.","商家通过谷歌广告触达潜在客户。"],
      ["Consumers","消费者","Individuals use Search, Maps, YouTube and Android devices.","个人用户使用搜索、地图、YouTube 和安卓设备。"],
      ["Businesses","企业","Organizations buy Google Cloud and Workspace services.","机构采购谷歌云与 Workspace 服务。"],
    ],
    channels:[
      ["Web and mobile apps","网站与应用","Browsers and mobile apps distribute search and content services.","浏览器与移动应用提供搜索和内容服务。"],
      ["Device partners","设备合作方","Device makers and browser partners distribute Google products.","设备厂商和浏览器合作伙伴分发谷歌产品。"],
      ["Enterprise sales","企业直销","Sales teams help organizations deploy cloud services.","销售团队协助机构部署云服务。"],
    ],
    moat:[
      ["Search distribution","搜索分发","Google Search is accessible across browsers and devices.","谷歌搜索覆盖多种浏览器和设备。"],
      ["Developer ecosystem","开发者生态","Developers build applications on Android and Google Cloud.","开发者在安卓和谷歌云上构建应用。"],
    ],
    growth_focus:[
      ["AI products","人工智能产品","Gemini models support AI functions across Google products.","Gemini 模型为多款谷歌产品提供人工智能功能。"],
      ["Cloud services","云服务","Cloud products include infrastructure, analytics and collaboration tools.","云产品包括基础设施、分析和协作工具。"],
    ],
    key_dependencies:[
      ["Computing capacity","计算能力","Search and AI services depend on servers, chips and electricity.","搜索和人工智能服务依赖服务器、芯片和电力。"],
      ["Distribution agreements","分销协议","Some distribution arrangements require payments to partners.","部分分发协议要求向合作伙伴支付费用。"],
      ["Privacy regulation","隐私监管","Data protection rules affect advertising and personalization.","数据保护规定影响广告与个性化服务。"],
    ],
  },
  META:{
    tagline:["Meta sells advertising across its social platforms and develops immersive devices.","Meta 在社交平台销售广告并开发沉浸式设备。"],
    products:[
      ["Quest","Quest"],
      ["Smart glasses","智能眼镜"],
    ],
    services:[
      ["Facebook","Facebook"],
      ["Instagram","Instagram"],
      ["WhatsApp","WhatsApp"],
      ["Messenger","Messenger"],
    ],
    revenue_model:[
      ["Advertising","广告","Advertisers pay to display ads across Facebook, Instagram and other services.","广告主为在脸书、Instagram 等服务展示广告付费。"],
      ["Devices and software","设备与软件","Reality Labs sells devices and related digital content.","现实实验室销售设备及相关数字内容。"],
    ],
    customers:[
      ["Advertisers","广告主","Brands and smaller firms use self-service advertising tools.","品牌商和小型企业使用自助广告工具。"],
      ["People and creators","个人和创作者","Users create, share and discover content across the apps.","用户在各应用创作、分享与发现内容。"],
      ["Businesses","企业","Businesses use messaging and commerce tools to serve customers.","企业通过消息和商务工具服务客户。"],
    ],
    channels:[
      ["Mobile and web apps","移动应用与网站","Mobile applications and websites distribute Meta services.","移动应用与网站提供 Meta 服务。"],
      ["Advertising tools","广告工具","Advertisers manage campaigns using Ads Manager and related tools.","广告主通过广告管理工具投放和管理广告。"],
      ["Retail partners","零售伙伴","Retailers sell Quest devices and smart glasses.","零售商销售 Quest 设备与智能眼镜。"],
    ],
    moat:[
      ["Social networks","社交网络","Existing connections help users discover people and content.","现有社交关系帮助用户发现其他用户和内容。"],
      ["Ad delivery infrastructure","广告投放设施","Ad systems match campaigns to audiences and measure performance.","广告系统将广告与受众匹配并衡量投放效果。"],
    ],
    growth_focus:[
      ["AI recommendations","人工智能推荐","Recommendation systems select videos and posts for each user.","推荐系统为用户筛选视频与帖子。"],
      ["Business messaging","商业消息","Companies can use WhatsApp and Messenger to communicate with customers.","企业可通过 WhatsApp 和 Messenger 与客户沟通。"],
      ["Wearables","可穿戴设备","Meta develops smart glasses and immersive headsets.","Meta 研发智能眼镜与沉浸式头戴设备。"],
    ],
    key_dependencies:[
      ["Mobile platforms","移动平台","Mobile operating systems set rules for app distribution and data access.","移动操作系统规定应用分发与数据访问规则。"],
      ["Data centers","数据中心","Content delivery and AI models require computing infrastructure.","内容分发与人工智能模型需要计算基础设施。"],
      ["Privacy regulation","隐私监管","Privacy requirements affect how data can be used for advertising.","隐私要求影响广告业务对数据的使用。"],
    ],
  },
};
profiles.GOOG=profiles.GOOGL;

// The short bilingual summaries from the original site accompany these
// particular annual reports only. A replacement 10-K uses its own excerpts.
const source:Record<string,string>={
  "0001193125-26-323660":"MSFT","0000320193-26-000026":"AAPL",
  "0001045810-26-000021":"NVDA","0001628280-26-003952":"TSLA",
  "0001652044-26-000018":"GOOGL","0001628280-26-003942":"META",
  "0001018724-26-000004":"AMZN","0001091667-26-000017":"CHTR",
};

export function synopsis(accession:string,language:"en"|"zh"|"mix"){
  const symbol=source[accession];
  if(!symbol||!Object.hasOwn(profiles,symbol))return;
  const data=profiles[symbol];
  const i=language==="en"?0:1;
  const chip=(p:Pair):Cited=>({text:p[i],citations:[]});
  const group=(name:Group):Cited[]=>data[name].map(row=>({text:row[i],detail:row[i+2],citations:[]}));
  return {
    tagline:chip(data.tagline),products:data.products.map(chip),services:data.services.map(chip),
    revenue_model:group("revenue_model"),customers:group("customers"),channels:group("channels"),
    moat:group("moat"),growth_focus:group("growth_focus"),key_dependencies:group("key_dependencies"),
    competitors:[],meta:{model:"Editorial",citations_total:0,citations_verified:0}
  } satisfies Omit<Profile,"filing">;
}
